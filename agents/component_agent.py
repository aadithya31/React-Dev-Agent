"""
Agent 2 — Component Identification Agent.

Analyzes the ParsedStructure from Agent 1 to:
- Identify logical component boundaries in the DOM tree
- Assign PascalCase names and semantic purposes
- Map CSS classes to Tailwind utility equivalents
- Detect potential props and state hooks
- Build a ComponentMap with nodes and RENDERS/HAS_PROP/HAS_STATE edges
"""

from __future__ import annotations

import logging
import re
from typing import Any

from langfuse import observe

from agents.parser_agent import _DOMTreeBuilder

from memory.schemas import (
    ComponentMap,
    GraphEdge,
    MigrationStatus,
    ParsedStructure,
    Prop,
    SemanticPurpose,
    StateVariable,
    TypeScriptType,
    UIComponentNode,
)

logger = logging.getLogger(__name__)

# ── Tag-to-semantic mapping ────────────────────────────────────────────────

_TAG_SEMANTIC_MAP: dict[str, SemanticPurpose] = {
    "nav": SemanticPurpose.NAVIGATION,
    "header": SemanticPurpose.NAVIGATION,
    "footer": SemanticPurpose.NAVIGATION,
    "form": SemanticPurpose.FORM,
    "input": SemanticPurpose.FORM,
    "textarea": SemanticPurpose.FORM,
    "select": SemanticPurpose.FORM,
    "button": SemanticPurpose.INTERACTIVE,
    "a": SemanticPurpose.INTERACTIVE,
    "img": SemanticPurpose.MEDIA,
    "video": SemanticPurpose.MEDIA,
    "audio": SemanticPurpose.MEDIA,
    "table": SemanticPurpose.DATA_TABLE,
    "section": SemanticPurpose.LAYOUT,
    "main": SemanticPurpose.LAYOUT,
    "aside": SemanticPurpose.LAYOUT,
    "article": SemanticPurpose.DISPLAY,
    "p": SemanticPurpose.TEXT,
    "h1": SemanticPurpose.TEXT,
    "h2": SemanticPurpose.TEXT,
    "h3": SemanticPurpose.TEXT,
    "span": SemanticPurpose.TEXT,
    "div": SemanticPurpose.CONTAINER,
    "ul": SemanticPurpose.DISPLAY,
    "ol": SemanticPurpose.DISPLAY,
    "li": SemanticPurpose.DISPLAY,
    "dialog": SemanticPurpose.MODAL,
}

# Common CSS property → Tailwind class mapping heuristics
_CSS_TO_TAILWIND: dict[str, str] = {
    "display-flex": "flex",
    "display-grid": "grid",
    "text-align-center": "text-center",
    "text-align-left": "text-left",
    "text-align-right": "text-right",
    "margin-auto": "mx-auto",
    "position-relative": "relative",
    "position-absolute": "absolute",
    "position-fixed": "fixed",
    "overflow-hidden": "overflow-hidden",
    "cursor-pointer": "cursor-pointer",
}

# Structural tags that signal component boundaries
_COMPONENT_BOUNDARY_TAGS = frozenset({
    "nav", "header", "footer", "main", "section", "aside",
    "article", "form", "dialog", "div",
})


class ComponentAgent:
    """
    Component Identification Agent (Agent 2).

    Walks the parsed DOM tree, identifies component boundaries,
    extracts props/state hints, and builds a full ComponentMap.
    """

    def __init__(self) -> None:
        self.name = "ComponentAgent"
        self._counter = 0
        self._used_names: set[str] = set()

    @observe(as_type="span")
    def run(self, parsed: ParsedStructure) -> ComponentMap:
        """Execute component identification on the parsed structure."""
        logger.info("[%s] Identifying component boundaries...", self.name)

        self._counter = 0
        self._used_names = set()
        components: list[UIComponentNode] = []
        edges: list[GraphEdge] = []

        # Walk the DOM tree top-down
        root_children = parsed.dom_tree.get("children", [])
        for child in root_children:
            self._walk_tree(child, components, edges, parsed.md_sections)

        # Determine top-level components: those not targeted by any RENDERS edge
        child_ids_in_edges = {
            e.target_id for e in edges if e.relationship == "RENDERS"
        }
        all_comp_ids = {c.component_id for c in components}
        top_level_ids = [
            c.component_id for c in components
            if c.component_id not in child_ids_in_edges
        ]

        # Create a synthetic App root if there are 0 or 2+ top-level components
        if len(top_level_ids) == 1:
            root_id = top_level_ids[0]
        else:
            root_id = self._make_id("app")
            root_component = UIComponentNode(
                component_id=root_id,
                name="App",
                source_html_tag="div",
                semantic_purpose=SemanticPurpose.CONTAINER,
                tailwind_classes=["min-h-screen"],
                children_ids=top_level_ids,
                migration_status=MigrationStatus.IDENTIFIED,
                raw_html_snippet=parsed.raw_html[:500],
                md_context=parsed.raw_md[:500] if parsed.raw_md else None,
            )
            components.append(root_component)
            # Create RENDERS edges from App → top-level components
            for child_id in top_level_ids:
                edges.append(
                    GraphEdge(
                        source_id=root_id,
                        target_id=child_id,
                        relationship="RENDERS",
                    )
                )

        logger.info(
            "[%s] Identified %d components and %d relationships.",
            self.name,
            len(components),
            len(edges),
        )

        return ComponentMap(
            components=components,
            edges=edges,
            root_component_id=root_id,
        )

    # ── Internal tree walker ───────────────────────────────────────────

    def _walk_tree(
        self,
        node: dict[str, Any],
        components: list[UIComponentNode],
        edges: list[GraphEdge],
        md_sections: list[dict[str, str]],
        parent_id: str | None = None,
    ) -> str | None:
        """Recursively walk the DOM tree and identify components."""
        tag = node.get("tag", "div").lower()

        # Decide if this node is a component boundary
        is_boundary = (
            tag in _COMPONENT_BOUNDARY_TAGS
            or node.get("id")
            or len(node.get("classes", [])) >= 2
        )

        if not is_boundary:
            # Pass through — process children under the same parent
            for child in node.get("children", []):
                self._walk_tree(child, components, edges, md_sections, parent_id)
            return parent_id

        # ── Create a component for this boundary node ──────────────────
        comp_id = self._make_id(tag)
        comp_name = self._generate_name(node)
        semantic = _TAG_SEMANTIC_MAP.get(tag, SemanticPurpose.CONTAINER)

        # Extract tailwind classes
        tw_classes = self._extract_tailwind_classes(node)

        # Detect props from attributes
        props = self._detect_props(node)

        # Detect state from interactive patterns
        state_vars = self._detect_state(node, tag)

        # Find relevant MD context
        md_context = self._find_md_context(comp_name, md_sections)

        # Collect children IDs
        children_ids: list[str] = []
        for child in node.get("children", []):
            child_id = self._walk_tree(
                child, components, edges, md_sections, comp_id
            )
            if child_id and child_id != comp_id:
                children_ids.append(child_id)

        # Reconstruct the actual HTML content for this component's subtree
        raw_html = _DOMTreeBuilder.reconstruct_html(node)[:4000]
        text_content = _DOMTreeBuilder.extract_text_content(node)[:2000]

        component = UIComponentNode(
            component_id=comp_id,
            name=comp_name,
            source_html_tag=tag,
            semantic_purpose=semantic,
            tailwind_classes=tw_classes,
            props=props,
            state_variables=state_vars,
            children_ids=children_ids,
            migration_status=MigrationStatus.IDENTIFIED,
            raw_html_snippet=raw_html,
            text_content=text_content,
            md_context=md_context,
        )

        components.append(component)

        # Create RENDERS edge from parent
        if parent_id:
            edges.append(
                GraphEdge(
                    source_id=parent_id,
                    target_id=comp_id,
                    relationship="RENDERS",
                )
            )

        # Create HAS_PROP edges
        for prop in props:
            edges.append(
                GraphEdge(
                    source_id=comp_id,
                    target_id=f"{comp_id}__prop__{prop.name}",
                    relationship="HAS_PROP",
                    metadata={"prop_name": prop.name},
                )
            )

        # Create HAS_STATE edges
        for sv in state_vars:
            edges.append(
                GraphEdge(
                    source_id=comp_id,
                    target_id=f"{comp_id}__state__{sv.hook_name}",
                    relationship="HAS_STATE",
                    metadata={"hook_name": sv.hook_name},
                )
            )

        return comp_id

    # ── Helpers ────────────────────────────────────────────────────────

    def _make_id(self, tag: str) -> str:
        self._counter += 1
        return f"comp_{tag}_{self._counter}"

    def _generate_name(self, node: dict[str, Any]) -> str:
        """Generate a PascalCase component name from the node's attributes."""
        tag = node.get("tag", "div")
        element_id = node.get("id", "")
        classes = node.get("classes", [])

        if element_id:
            raw_name = self._to_pascal_case(element_id)
        elif classes:
            # Use the first meaningful class
            meaningful = [c for c in classes if not c.startswith(("js-", "u-"))]
            if meaningful:
                raw_name = self._to_pascal_case(meaningful[0])
            else:
                raw_name = self._to_pascal_case(f"{tag}-section")
        else:
            raw_name = self._to_pascal_case(f"{tag}-section")

        name = raw_name
        counter = 1
        while name in self._used_names:
            counter += 1
            name = f"{raw_name}{counter}"
        self._used_names.add(name)
        return name

    @staticmethod
    def _to_pascal_case(name: str) -> str:
        """Convert kebab/snake/space/utility-separated name to valid PascalCase JS identifier."""
        # Replace decimals in numbers (e.g., 1.5 -> 1_5)
        name = re.sub(r"(\d+)\.(\d+)", r"\1_\2", name)
        # Split by any non-alphanumeric character
        parts = re.split(r"[^a-zA-Z0-9]+", name)
        pascal = "".join(word.capitalize() for word in parts if word)
        if not pascal:
            return "Component"
        # Ensure identifier does not start with a digit
        if pascal[0].isdigit():
            pascal = f"Comp{pascal}"
        return pascal

    def _extract_tailwind_classes(self, node: dict[str, Any]) -> list[str]:
        """Map existing CSS classes to Tailwind utilities or pass through."""
        classes = node.get("classes", [])
        tw: list[str] = []
        for cls in classes:
            # If already looks like a Tailwind class, keep it
            if re.match(r"^[a-z]+-", cls) or cls in (
                "flex", "grid", "block", "inline", "hidden", "relative", "absolute",
            ):
                tw.append(cls)
            else:
                # Try CSS-to-Tailwind mapping
                mapped = _CSS_TO_TAILWIND.get(cls)
                if mapped:
                    tw.append(mapped)

        # Add sensible defaults based on tag
        tag = node.get("tag", "")
        if tag in ("section", "main") and not tw:
            tw.extend(["w-full", "py-8", "px-6", "bg-slate-800/40", "rounded-xl", "border", "border-slate-700/50", "text-slate-100"])
        elif tag == "nav" and not tw:
            tw.extend(["flex", "items-center", "justify-between", "p-4", "bg-slate-900/80", "rounded-lg", "border", "border-slate-800", "text-slate-100"])
        elif tag == "form" and not tw:
            tw.extend(["flex", "flex-col", "gap-4", "w-full", "max-w-md", "p-6", "bg-slate-800/60", "rounded-xl", "border", "border-slate-700", "text-slate-100"])
        elif not tw:
            tw.extend(["p-4", "rounded-lg", "bg-slate-800/30", "border", "border-slate-800", "text-slate-200"])

        return tw

    def _detect_props(self, node: dict[str, Any]) -> list[Prop]:
        """Infer props from HTML attributes and patterns."""
        props: list[Prop] = []
        attrs = node.get("attrs", {})

        # href → prop
        if "href" in attrs:
            props.append(Prop(
                name="href",
                ts_type=TypeScriptType.STRING,
                required=True,
                description="Navigation URL.",
            ))

        # src → prop
        if "src" in attrs:
            props.append(Prop(
                name="src",
                ts_type=TypeScriptType.STRING,
                required=True,
                description="Resource source URL.",
            ))

        # alt → prop
        if "alt" in attrs:
            props.append(Prop(
                name="alt",
                ts_type=TypeScriptType.STRING,
                required=False,
                default_value="''",
                description="Alternative text for accessibility.",
            ))

        # data- attributes → props
        for key, val in attrs.items():
            if key.startswith("data-"):
                prop_name = self._to_camel_case(key.replace("data-", ""))
                props.append(Prop(
                    name=prop_name,
                    ts_type=TypeScriptType.STRING,
                    required=False,
                    description=f"Data attribute derived from {key}.",
                ))

        # Text content → children prop
        text = node.get("text", "")
        if text and node.get("tag") in ("button", "a", "h1", "h2", "h3", "p", "span"):
            props.append(Prop(
                name="children",
                ts_type=TypeScriptType.REACT_NODE,
                required=False,
                default_value=f"'{text}'",
                description="Text content.",
            ))

        return props

    def _detect_state(
        self, node: dict[str, Any], tag: str
    ) -> list[StateVariable]:
        """Infer state hooks from interactive element patterns."""
        state: list[StateVariable] = []
        attrs = node.get("attrs", {})

        # Forms → form state
        if tag == "form":
            state.append(StateVariable(
                hook_name="formData",
                custom_type="Record<string, string>",
                default_value="{}",
                actions=["handleChange", "handleSubmit"],
            ))
            state.append(StateVariable(
                hook_name="isSubmitting",
                ts_type=TypeScriptType.BOOLEAN,
                default_value="false",
                actions=["handleSubmit"],
            ))

        # Toggleable elements
        if tag in ("dialog", "nav") or "toggle" in str(attrs):
            state.append(StateVariable(
                hook_name="isOpen",
                ts_type=TypeScriptType.BOOLEAN,
                default_value="false",
                actions=["handleToggle", "handleClose"],
            ))

        # Input elements
        if tag in ("input", "textarea", "select"):
            input_name = attrs.get("name", "value")
            state.append(StateVariable(
                hook_name=self._to_camel_case(input_name),
                ts_type=TypeScriptType.STRING,
                default_value="''",
                actions=["handleChange"],
            ))

        return state

    @staticmethod
    def _to_camel_case(name: str) -> str:
        parts = re.split(r"[-_\s]+", name)
        if not parts:
            return name
        return parts[0].lower() + "".join(w.capitalize() for w in parts[1:])

    def _find_md_context(
        self, comp_name: str, md_sections: list[dict[str, str]]
    ) -> str | None:
        """Find the most relevant MD section for a component name."""
        name_lower = comp_name.lower()
        for section in md_sections:
            heading_lower = section["heading"].lower()
            # Fuzzy match: check if component name words appear in heading
            name_words = re.findall(r"[a-z]+", name_lower)
            if any(w in heading_lower for w in name_words if len(w) > 2):
                return f"## {section['heading']}\n{section['content']}"
        return None
