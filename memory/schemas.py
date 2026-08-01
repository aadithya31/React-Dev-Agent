"""
Pydantic ontology models for the React migration memory layer.

These schemas define the structured data contracts used throughout the
multi-agent pipeline for UI component representation in the Graphiti/Neo4j
temporal knowledge graph.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Enums ──────────────────────────────────────────────────────────────────

class SemanticPurpose(str, Enum):
    """High-level semantic role a UI component fulfils."""
    LAYOUT = "layout"
    NAVIGATION = "navigation"
    FORM = "form"
    DISPLAY = "display"
    INTERACTIVE = "interactive"
    MEDIA = "media"
    CONTAINER = "container"
    TEXT = "text"
    DATA_TABLE = "data_table"
    MODAL = "modal"
    FEEDBACK = "feedback"


class TypeScriptType(str, Enum):
    """Common TypeScript types for props and state."""
    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"
    STRING_ARRAY = "string[]"
    NUMBER_ARRAY = "number[]"
    OBJECT = "Record<string, unknown>"
    REACT_NODE = "React.ReactNode"
    FUNCTION = "() => void"
    CALLBACK = "(value: unknown) => void"
    ANY = "any"


class MigrationStatus(str, Enum):
    """Pipeline stage tracking for each component node."""
    PENDING = "pending"
    PARSED = "parsed"
    IDENTIFIED = "identified"
    CODE_GENERATED = "code_generated"
    REVIEWED = "reviewed"
    FINALIZED = "finalized"


# ── Prop ───────────────────────────────────────────────────────────────────

class Prop(BaseModel):
    """Represents a single React component prop."""

    name: str = Field(
        ...,
        description="Prop name in camelCase (e.g. 'onClick', 'isDisabled').",
    )
    ts_type: TypeScriptType = Field(
        default=TypeScriptType.STRING,
        description="TypeScript data type for this prop.",
    )
    custom_type: Optional[str] = Field(
        default=None,
        description="Custom TS type expression; overrides ts_type if set.",
    )
    required: bool = Field(
        default=True,
        description="Whether the prop is required (non-optional).",
    )
    default_value: Optional[str] = Field(
        default=None,
        description="Default value as a string literal for destructuring.",
    )
    description: str = Field(
        default="",
        description="Context description derived from Markdown docs.",
    )

    @property
    def resolved_type(self) -> str:
        return self.custom_type if self.custom_type else self.ts_type.value


# ── StateVariable ──────────────────────────────────────────────────────────

class StateVariable(BaseModel):
    """Represents a React useState hook variable."""

    hook_name: str = Field(
        ...,
        description="State variable name (e.g. 'isOpen' for useState).",
    )
    ts_type: TypeScriptType = Field(
        default=TypeScriptType.STRING,
        description="TypeScript data type for the state value.",
    )
    custom_type: Optional[str] = Field(
        default=None,
        description="Custom TS type; overrides ts_type if set.",
    )
    default_value: str = Field(
        default="''",
        description="Default initialization value for useState().",
    )
    actions: list[str] = Field(
        default_factory=list,
        description="Event handler names that modify this state.",
    )

    @property
    def setter_name(self) -> str:
        return f"set{self.hook_name[0].upper()}{self.hook_name[1:]}"

    @property
    def resolved_type(self) -> str:
        return self.custom_type if self.custom_type else self.ts_type.value


# ── UIComponentNode ────────────────────────────────────────────────────────

class UIComponentNode(BaseModel):
    """Core node representing a React component in the knowledge graph."""

    component_id: str = Field(
        ..., description="Unique identifier in the graph."
    )
    name: str = Field(
        ..., description="PascalCase React component name."
    )
    source_html_tag: str = Field(
        default="div", description="Original HTML tag from legacy source."
    )
    semantic_purpose: SemanticPurpose = Field(
        default=SemanticPurpose.CONTAINER,
        description="Semantic role derived from MD context.",
    )
    tailwind_classes: list[str] = Field(
        default_factory=list,
        description="Tailwind CSS utility classes for layout/style.",
    )
    props: list[Prop] = Field(
        default_factory=list, description="Typed props accepted."
    )
    state_variables: list[StateVariable] = Field(
        default_factory=list, description="Internal useState hooks."
    )
    children_ids: list[str] = Field(
        default_factory=list,
        description="Ordered child component IDs for tree reconstruction.",
    )
    migration_status: MigrationStatus = Field(
        default=MigrationStatus.PENDING,
        description="Current pipeline stage.",
    )
    raw_html_snippet: Optional[str] = Field(
        default=None, description="Original HTML snippet for auditing."
    )
    md_context: Optional[str] = Field(
        default=None, description="Relevant Markdown documentation section."
    )

    @property
    def class_name_string(self) -> str:
        return " ".join(self.tailwind_classes)

    @property
    def has_state(self) -> bool:
        return len(self.state_variables) > 0

    @property
    def has_props(self) -> bool:
        return len(self.props) > 0


# ── Graph Edge ─────────────────────────────────────────────────────────────

class GraphEdge(BaseModel):
    """Typed relationship between two nodes in the knowledge graph."""
    source_id: str = Field(..., description="ID of the source node.")
    target_id: str = Field(..., description="ID of the target node.")
    relationship: str = Field(
        ..., description="Relationship type (RENDERS, HAS_PROP, HAS_STATE, DEPENDS_ON)."
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Arbitrary edge metadata."
    )


# ── Inter-Agent Data Transfer Objects ──────────────────────────────────────

class ParsedStructure(BaseModel):
    """Output from Agent 1 (Structural Parsing Agent)."""
    html_elements: list[dict[str, Any]] = Field(default_factory=list)
    md_sections: list[dict[str, str]] = Field(default_factory=list)
    dom_tree: dict[str, Any] = Field(default_factory=dict)
    raw_html: str = Field(default="")
    raw_md: str = Field(default="")


class ComponentMap(BaseModel):
    """Output from Agent 2 (Component Identification Agent)."""
    components: list[UIComponentNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    root_component_id: Optional[str] = Field(default=None)


class GeneratedFile(BaseModel):
    """A single generated React component file."""
    file_name: str
    file_path: str
    content: str
    component_id: str


class CodeGenResult(BaseModel):
    """Output from Agent 3 (Code Generation Agent)."""
    files: list[GeneratedFile] = Field(default_factory=list)
    index_file: Optional[str] = Field(default=None)
