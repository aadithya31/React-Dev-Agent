"""
Agent 3 — React Code Generation Agent (LLM-powered).

Traverses the finalized component subgraph from the Graphiti memory layer
and generates production-ready React functional components in TypeScript
with Tailwind CSS v3 utility-first styling.

Uses LLM (NVIDIA NIM / DeepSeek V4 Pro primary, Gemini fallback) to
generate high-fidelity React components from the original HTML context.
Falls back to rule-based template generation when no LLM is available.
"""

from __future__ import annotations

import logging
import re
import textwrap
from typing import Any, Callable, Optional

from langfuse import observe

from agents.llm_client import LLMClient
from memory.graphiti_client import GraphitiClient
from memory.schemas import (
    CodeGenResult,
    GeneratedFile,
    MigrationStatus,
    Prop,
    StateVariable,
    UIComponentNode,
    TypeScriptType,
)

logger = logging.getLogger(__name__)


# ── System prompt for LLM code generation ──────────────────────────────────

_SYSTEM_PROMPT = """\
You are an expert React/TypeScript developer specializing in pixel-perfect HTML-to-React migrations.

Your job is to convert HTML snippets into clean, production-ready React functional components using:
- TypeScript with proper typing
- Tailwind CSS v3 utility classes for ALL styling
- Named exports (export const ComponentName: React.FC = ...)

CRITICAL RULES:
1. Preserve ALL text content, labels, values, and data from the original HTML exactly as-is
2. Match the visual layout (flexbox, grid, spacing, colors, typography) as closely as possible
3. Convert CSS classes to equivalent Tailwind utilities
4. Use semantic HTML tags where appropriate
5. Return ONLY the TypeScript React code — no markdown fences, no explanation, no comments about the conversion
6. Always include `import React from 'react';` and other necessary imports
7. Use dark theme Tailwind classes (bg-slate-900, bg-slate-800, text-slate-100, etc.) matching the original design
8. For status badges, use appropriate colors (green for active/online, orange for warnings, etc.)
"""


class CodeGenAgent:
    """
    React Code Generation Agent (Agent 3).

    Uses LLM to generate high-fidelity React components from parsed HTML.
    Falls back to template-based generation when no LLM is available.
    """

    def __init__(
        self,
        graphiti: GraphitiClient,
        enable_visual_validation: bool = True,
        output_dir: str = "./output",
        llm_provider: str = "gemini",
    ) -> None:
        self.name = "CodeGenAgent"
        self.graphiti = graphiti
        self.enable_visual_validation = enable_visual_validation
        self.output_dir = output_dir
        self._llm = LLMClient(provider=llm_provider)

    @observe(as_type="span")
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

        if self._llm.is_available:
            logger.info("[%s] Using LLM backend: %s", self.name, self._llm.backend_name)
            files = await self._generate_with_llm(sorted_nodes, id_to_node)
        else:
            logger.warning("[%s] No LLM available — using template fallback.", self.name)
            files = self._generate_with_templates(sorted_nodes, id_to_node)

        # Update migration status
        for node in sorted_nodes:
            self.graphiti.update_migration_status(
                node.component_id, MigrationStatus.CODE_GENERATED
            )

        # Generate barrel export
        index_content = self._generate_index(files)

        logger.info("[%s] Generated %d component files.", self.name, len(files))

        return CodeGenResult(files=files, index_file=index_content)

    # ── LLM-powered generation ─────────────────────────────────────────

    async def _generate_with_llm(
        self,
        sorted_nodes: list[UIComponentNode],
        id_to_node: dict[str, UIComponentNode],
    ) -> list[GeneratedFile]:
        """Generate all components using LLM, one at a time (leaves first)."""
        files: list[GeneratedFile] = []
        generated_code: dict[str, str] = {}  # comp_name -> code

        for node in sorted_nodes:
            try:
                prompt = self._build_component_prompt(node, id_to_node, generated_code)
                code = await self._llm.generate(prompt, system_prompt=_SYSTEM_PROMPT)

                # Basic validation: ensure it has an export
                if f"export" not in code:
                    code = self._wrap_as_export(node.name, code)

                generated_code[node.name] = code

                file = GeneratedFile(
                    file_name=f"{node.name}.tsx",
                    file_path=f"components/{node.name}.tsx",
                    content=code,
                    component_id=node.component_id,
                )
                files.append(file)
                logger.info("[%s] ✓ LLM generated: %s", self.name, node.name)

            except Exception as exc:
                logger.warning(
                    "[%s] LLM generation failed for %s, using template: %s",
                    self.name, node.name, exc,
                )
                # Fallback to template for this component
                code = self._generate_component_template(node, id_to_node)
                generated_code[node.name] = code
                file = GeneratedFile(
                    file_name=f"{node.name}.tsx",
                    file_path=f"components/{node.name}.tsx",
                    content=code,
                    component_id=node.component_id,
                )
                files.append(file)

        return files

    def _build_component_prompt(
        self,
        node: UIComponentNode,
        id_to_node: dict[str, UIComponentNode],
        generated_code: dict[str, str],
    ) -> str:
        """Build the LLM prompt for a single component."""
        parts: list[str] = []

        parts.append(f"## Component: {node.name}")
        parts.append(f"## Semantic Role: {node.semantic_purpose.value}")
        parts.append(f"## Original HTML Tag: <{node.source_html_tag}>")

        # Original HTML content — the key context
        if node.raw_html_snippet:
            parts.append(f"\n## Original HTML Content:\n```html\n{node.raw_html_snippet}\n```")

        # Text content summary
        if node.text_content:
            parts.append(f"\n## Text Content Found:\n{node.text_content}")

        # Markdown documentation context
        if node.md_context:
            parts.append(f"\n## Documentation Context:\n{node.md_context}")

        # Child components that this component should render
        if node.children_ids:
            children_info: list[str] = []
            for child_id in node.children_ids:
                child = id_to_node.get(child_id)
                if child:
                    child_desc = f"- `{child.name}` ({child.semantic_purpose.value})"
                    if child.text_content:
                        child_desc += f" — contains: \"{child.text_content[:80]}\""
                    children_info.append(child_desc)

            if children_info:
                parts.append(f"\n## Child Components to Import and Render:")
                parts.append(f"Import these from the same directory and render them inside this component:")
                parts.extend(children_info)

        # Existing Tailwind class hints
        if node.tailwind_classes:
            parts.append(f"\n## Suggested Tailwind Classes: {' '.join(node.tailwind_classes)}")

        # Props hints
        if node.props:
            prop_lines = []
            for p in node.props:
                default = f" = {p.default_value}" if p.default_value else ""
                prop_lines.append(f"- {p.name}: {p.resolved_type}{default} — {p.description}")
            parts.append(f"\n## Detected Props:\n" + "\n".join(prop_lines))

        # State hints
        if node.state_variables:
            state_lines = []
            for sv in node.state_variables:
                state_lines.append(f"- useState<{sv.resolved_type}>('{sv.hook_name}', default={sv.default_value})")
            parts.append(f"\n## Detected State Hooks:\n" + "\n".join(state_lines))

        # Instructions
        parts.append(f"\n## Requirements:")
        parts.append(f"- Component name: {node.name}")
        parts.append(f"- Export: named export `export const {node.name}: React.FC = ...`")
        parts.append(f"- Styling: Tailwind CSS v3 utilities only (dark theme: slate-900/800/700 backgrounds, slate-100/200/300 text)")
        parts.append(f"- Preserve ALL text content from the original HTML exactly")
        parts.append(f"- Match the visual structure and layout of the original")

        if node.children_ids:
            child_names = [id_to_node[cid].name for cid in node.children_ids if cid in id_to_node]
            if child_names:
                imports = "\n".join(f"import {{ {n} }} from './{n}';" for n in child_names)
                parts.append(f"\n- Import child components like:\n```\n{imports}\n```")
                parts.append(f"- Render children in the appropriate locations within the component's JSX")
        else:
            parts.append(f"- This is a LEAF component (no children to import)")

        parts.append(f"\nGenerate ONLY the complete TypeScript React component code. No explanations.")

        return "\n".join(parts)

    @staticmethod
    def _wrap_as_export(name: str, code: str) -> str:
        """Ensure the code has proper React imports and named export."""
        if "import React" not in code:
            code = "import React from 'react';\n\n" + code
        if f"export const {name}" not in code and f"export default" not in code:
            # Wrap the code in a named export
            code += f"\n\nexport {{ {name} }};\n"
        return code

    # ── Template-based fallback ────────────────────────────────────────

    def _generate_with_templates(
        self,
        sorted_nodes: list[UIComponentNode],
        id_to_node: dict[str, UIComponentNode],
    ) -> list[GeneratedFile]:
        """Generate components using rule-based templates (fallback)."""
        files: list[GeneratedFile] = []
        for node in sorted_nodes:
            code = self._generate_component_template(node, id_to_node)
            file = GeneratedFile(
                file_name=f"{node.name}.tsx",
                file_path=f"components/{node.name}.tsx",
                content=code,
                component_id=node.component_id,
            )
            files.append(file)
        return files

    def _generate_component_template(
        self,
        node: UIComponentNode,
        id_to_node: dict[str, UIComponentNode],
    ) -> str:
        """Generate a single React component using templates."""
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
        """Generate destructured props argument with safe fallback defaults."""
        parts: list[str] = []
        for prop in node.props:
            if prop.default_value:
                parts.append(f"{prop.name} = {prop.default_value}")
            elif prop.ts_type == TypeScriptType.STRING:
                parts.append(f"{prop.name} = '{prop.name}'")
            elif prop.ts_type == TypeScriptType.BOOLEAN:
                parts.append(f"{prop.name} = false")
            elif prop.ts_type == TypeScriptType.NUMBER:
                parts.append(f"{prop.name} = 0")
            else:
                parts.append(f"{prop.name}")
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
            else:
                # Use text_content if available, otherwise fall back to component name
                display_text = node.text_content or node.name
                lines.append(f'{indent}  <h2 className="text-xl font-bold mb-2 text-slate-100">{display_text[:100]}</h2>')
                if node.md_context:
                    desc = node.md_context.split("\n")[0].replace("#", "").strip()
                    if desc:
                        lines.append(f'{indent}  <p className="text-sm text-slate-400">{desc}</p>')
                else:
                    lines.append(f'{indent}  <p className="text-sm text-slate-400">{node.semantic_purpose.value.capitalize()} component</p>')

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
        """Generate barrel export index.ts (deduplicated)."""
        lines: list[str] = [
            "// Auto-generated barrel exports",
            "// Do not edit manually",
            "",
        ]
        seen: set[str] = set()
        for f in files:
            comp_name = f.file_name.replace(".tsx", "")
            # Defensive check for valid JS identifier syntax
            clean_name = re.sub(r"(\d+)\.(\d+)", r"\1_\2", comp_name)
            clean_name = re.sub(r"[^a-zA-Z0-9_$]", "", clean_name)
            if clean_name and clean_name[0].isdigit():
                clean_name = f"Comp{clean_name}"
            if not clean_name:
                clean_name = comp_name

            if comp_name not in seen:
                seen.add(comp_name)
                lines.append(f"export {{ {clean_name} }} from './{comp_name}';")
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
