"""
Agent 3 — React Code Generation Agent.

Traverses the finalized component subgraph from the Graphiti memory layer
and renders production-ready React functional components in TypeScript
with Tailwind CSS utility-first styling.

Now includes Playwright-powered visual validation: after generating code,
each component is rendered in a headless browser and screenshotted for
visual grounding context.
"""

from __future__ import annotations

import logging
import textwrap
from typing import Any, Callable, Optional

from memory.graphiti_client import GraphitiClient
from memory.schemas import (
    CodeGenResult,
    GeneratedFile,
    MigrationStatus,
    Prop,
    StateVariable,
    UIComponentNode,
)

logger = logging.getLogger(__name__)

# Try to import the visual validator; gracefully degrade
try:
    from visual_validator import VisualValidator

    VISUAL_VALIDATOR_AVAILABLE = True
except ImportError:
    VISUAL_VALIDATOR_AVAILABLE = False
    logger.info("Visual validator not available — skipping visual grounding.")


class CodeGenAgent:
    """
    React Code Generation Agent (Agent 3).

    Queries the Graphiti memory layer for finalized component nodes,
    then generates clean TypeScript React component files with:
    - Proper import statements
    - Typed props interfaces
    - useState hooks
    - Tailwind className strings
    - Child component rendering
    """

    def __init__(
        self,
        graphiti: GraphitiClient,
        enable_visual_validation: bool = True,
        output_dir: str = "./output",
    ) -> None:
        self.name = "CodeGenAgent"
        self.graphiti = graphiti
        self.enable_visual_validation = enable_visual_validation and VISUAL_VALIDATOR_AVAILABLE
        self.output_dir = output_dir

    async def run(
        self,
        root_component_id: str,
        session_id: str = "default",
        on_screenshot: Optional[Callable[[str, str], None]] = None,
    ) -> CodeGenResult:
        """
        Generate React component files for the entire subtree.

        Args:
            root_component_id: ID of the root component to generate from.
            session_id: Session identifier for screenshot organization.
            on_screenshot: Optional callback(component_name, screenshot_path)
                          invoked after each component screenshot is captured.
        """
        logger.info("[%s] Starting code generation from root: %s", self.name, root_component_id)

        # Fetch the full subgraph
        nodes = self.graphiti.get_subgraph(root_component_id)
        if not nodes:
            logger.warning("[%s] No components found for root: %s", self.name, root_component_id)
            return CodeGenResult()

        # Sort: leaves first, root last (for dependency ordering)
        id_to_node = {n.component_id: n for n in nodes}
        sorted_nodes = self._topological_sort(nodes, id_to_node)

        files: list[GeneratedFile] = []
        for node in sorted_nodes:
            code = self._generate_component(node, id_to_node)
            file = GeneratedFile(
                file_name=f"{node.name}.tsx",
                file_path=f"components/{node.name}.tsx",
                content=code,
                component_id=node.component_id,
            )
            files.append(file)

            # Update migration status
            self.graphiti.update_migration_status(
                node.component_id, MigrationStatus.CODE_GENERATED
            )

        # Generate barrel export
        index_content = self._generate_index(files)

        logger.info("[%s] Generated %d component files.", self.name, len(files))

        result = CodeGenResult(files=files, index_file=index_content)

        # ── Visual validation via Playwright ──────────────────────────
        if self.enable_visual_validation:
            logger.info("[%s] Running Playwright visual validation...", self.name)
            try:
                validator = VisualValidator(output_dir=self.output_dir)
                screenshots = await validator.validate(
                    result,
                    session_id=session_id,
                    on_screenshot=on_screenshot,
                )
                result.screenshots = screenshots

                # Attach screenshot paths to individual files
                for gen_file in result.files:
                    comp_name = gen_file.file_name.replace(".tsx", "")
                    if comp_name in screenshots:
                        gen_file.screenshot_path = screenshots[comp_name]

                logger.info(
                    "[%s] Visual validation complete: %d/%d screenshots captured.",
                    self.name,
                    len(screenshots),
                    len(files),
                )
            except Exception as exc:
                logger.warning(
                    "[%s] Visual validation failed (non-fatal): %s", self.name, exc
                )
        else:
            logger.info("[%s] Visual validation skipped (disabled or unavailable).", self.name)

        return result

    # ── Code generation ────────────────────────────────────────────────

    def _generate_component(
        self,
        node: UIComponentNode,
        id_to_node: dict[str, UIComponentNode],
    ) -> str:
        """Generate a single React component's TypeScript source code."""
        sections: list[str] = []

        # 1. Imports
        sections.append(self._gen_imports(node, id_to_node))

        # 2. Props interface
        if node.has_props:
            sections.append(self._gen_props_interface(node))

        # 3. Component function
        sections.append(self._gen_component_body(node, id_to_node))

        return "\n".join(sections) + "\n"

    def _gen_imports(
        self,
        node: UIComponentNode,
        id_to_node: dict[str, UIComponentNode],
    ) -> str:
        """Generate import statements."""
        lines: list[str] = []

        # React imports
        react_imports = ["React"]
        if node.has_state:
            react_imports.append("useState")
        lines.append(f"import {{ {', '.join(react_imports)} }} from 'react';")

        # Child component imports
        for child_id in node.children_ids:
            child = id_to_node.get(child_id)
            if child:
                lines.append(f"import {{ {child.name} }} from './{child.name}';")

        return "\n".join(lines) + "\n"

    def _gen_props_interface(self, node: UIComponentNode) -> str:
        """Generate the TypeScript props interface."""
        lines = [f"interface {node.name}Props {{"]
        for prop in node.props:
            optional = "?" if not prop.required else ""
            comment = f"  /** {prop.description} */" if prop.description else ""
            if comment:
                lines.append(comment)
            lines.append(f"  {prop.name}{optional}: {prop.resolved_type};")
        lines.append("}")
        return "\n".join(lines) + "\n"

    def _gen_component_body(
        self,
        node: UIComponentNode,
        id_to_node: dict[str, UIComponentNode],
    ) -> str:
        """Generate the component function body."""
        lines: list[str] = []

        # Function signature
        props_arg = ""
        if node.has_props:
            destructured = self._gen_props_destructure(node)
            props_arg = destructured

        lines.append(
            f"export const {node.name}: React.FC"
            f"{'<' + node.name + 'Props>' if node.has_props else ''}"
            f" = ({props_arg}) => {{"
        )

        # State hooks
        for sv in node.state_variables:
            lines.append(self._gen_state_hook(sv))

        # Event handlers
        handlers = self._gen_event_handlers(node)
        if handlers:
            lines.append("")
            lines.extend(handlers)

        # Return JSX
        lines.append("")
        lines.append("  return (")
        lines.append(self._gen_jsx(node, id_to_node))
        lines.append("  );")
        lines.append("};")

        return "\n".join(lines)

    def _gen_props_destructure(self, node: UIComponentNode) -> str:
        """Generate destructured props argument."""
        parts: list[str] = []
        for prop in node.props:
            if prop.default_value and not prop.required:
                parts.append(f"{prop.name} = {prop.default_value}")
            else:
                parts.append(prop.name)
        return "{ " + ", ".join(parts) + " }"

    def _gen_state_hook(self, sv: StateVariable) -> str:
        """Generate a useState hook line."""
        type_annotation = f"<{sv.resolved_type}>" if sv.custom_type else ""
        return (
            f"  const [{sv.hook_name}, {sv.setter_name}] = "
            f"useState{type_annotation}({sv.default_value});"
        )

    def _gen_event_handlers(self, node: UIComponentNode) -> list[str]:
        """Generate event handler stubs from state variable actions."""
        handlers: list[str] = []
        seen: set[str] = set()

        for sv in node.state_variables:
            for action in sv.actions:
                if action in seen:
                    continue
                seen.add(action)
                handlers.append(f"  const {action} = () => {{")
                handlers.append(f"    // TODO: Implement {action}")
                handlers.append(f"    {sv.setter_name}({sv.default_value});")
                handlers.append("  };")
                handlers.append("")

        return handlers

    def _gen_jsx(
        self,
        node: UIComponentNode,
        id_to_node: dict[str, UIComponentNode],
    ) -> str:
        """Generate the JSX return block."""
        tag = node.source_html_tag
        class_string = node.class_name_string
        indent = "    "

        lines: list[str] = []
        lines.append(f'{indent}<{tag} className="{class_string}">')

        # Render children components
        if node.children_ids:
            for child_id in node.children_ids:
                child = id_to_node.get(child_id)
                if child:
                    child_props = self._gen_child_props(child)
                    lines.append(f"{indent}  <{child.name}{child_props} />")
        else:
            # Render children prop or static content
            has_children_prop = any(p.name == "children" for p in node.props)
            if has_children_prop:
                lines.append(f"{indent}  {{children}}")

        lines.append(f"{indent}</{tag}>")
        return "\n".join(lines)

    def _gen_child_props(self, child: UIComponentNode) -> str:
        """Generate prop pass-through string for a child component."""
        if not child.has_props:
            return ""
        parts: list[str] = []
        for prop in child.props:
            if prop.name == "children":
                continue
            if prop.required:
                parts.append(f'{prop.name}={{{prop.name}}}')
        if not parts:
            return ""
        return " " + " ".join(parts)

    def _generate_index(self, files: list[GeneratedFile]) -> str:
        """Generate barrel export index.ts."""
        lines: list[str] = [
            "// Auto-generated barrel exports",
            "// Do not edit manually",
            "",
        ]
        for f in files:
            comp_name = f.file_name.replace(".tsx", "")
            lines.append(f"export {{ {comp_name} }} from './{comp_name}';")
        return "\n".join(lines) + "\n"

    # ── Utilities ──────────────────────────────────────────────────────

    def _topological_sort(
        self,
        nodes: list[UIComponentNode],
        id_to_node: dict[str, UIComponentNode],
    ) -> list[UIComponentNode]:
        """Sort nodes so children come before parents (leaves first)."""
        visited: set[str] = set()
        result: list[UIComponentNode] = []

        def dfs(node_id: str) -> None:
            if node_id in visited:
                return
            visited.add(node_id)
            node = id_to_node.get(node_id)
            if not node:
                return
            for child_id in node.children_ids:
                dfs(child_id)
            result.append(node)

        for n in nodes:
            dfs(n.component_id)

        return result
