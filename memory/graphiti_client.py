"""
Graphiti / Neo4j memory layer client.

Provides a unified interface for upserting UIComponentNodes, Props,
StateVariables, and their relationships into a Neo4j-backed Graphiti
temporal knowledge graph.

When Neo4j is unavailable, operates in **in-memory mock mode** so the
full pipeline can be tested without infrastructure dependencies.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from memory.schemas import (
    ComponentMap,
    GraphEdge,
    MigrationStatus,
    UIComponentNode,
)

logger = logging.getLogger(__name__)

# Try to import neo4j; fall back to mock mode if unavailable
try:
    from neo4j import GraphDatabase  # type: ignore[import-untyped]

    NEO4J_AVAILABLE = True
except ImportError:
    NEO4J_AVAILABLE = False
    logger.info("neo4j driver not installed — running in mock mode.")


class GraphitiClient:
    """
    Manages the Graphiti/Neo4j connection and graph operations.

    Supports two modes:
    - **Live mode**: Connects to a running Neo4j instance.
    - **Mock mode**: Stores everything in-memory dicts for testing.
    """

    def __init__(
        self,
        uri: str = "bolt://localhost:7687",
        user: str = "neo4j",
        password: str = "password",
        database: str = "neo4j",
    ) -> None:
        self._uri = uri
        self._user = user
        self._password = password
        self._database = database
        self._driver: Any = None

        # In-memory fallback stores
        self._nodes: dict[str, dict[str, Any]] = {}
        self._edges: list[dict[str, Any]] = []

        self._connect()

    # ── Connection management ──────────────────────────────────────────

    def _connect(self) -> None:
        """Attempt to connect to Neo4j; fall back to mock mode."""
        if not NEO4J_AVAILABLE:
            logger.warning("Running GraphitiClient in MOCK mode (no neo4j driver).")
            return

        try:
            self._driver = GraphDatabase.driver(
                self._uri, auth=(self._user, self._password)
            )
            self._driver.verify_connectivity()
            logger.info("Connected to Neo4j at %s", self._uri)
            self._ensure_constraints()
        except Exception as exc:
            logger.warning(
                "Neo4j connection failed (%s) — falling back to mock mode.", exc
            )
            self._driver = None

    def _ensure_constraints(self) -> None:
        """Create uniqueness constraints on component_id."""
        if not self._driver:
            return
        with self._driver.session(database=self._database) as session:
            session.run(
                "CREATE CONSTRAINT IF NOT EXISTS "
                "FOR (c:UIComponent) REQUIRE c.component_id IS UNIQUE"
            )
            session.run(
                "CREATE CONSTRAINT IF NOT EXISTS "
                "FOR (p:Prop) REQUIRE p.uid IS UNIQUE"
            )
            session.run(
                "CREATE CONSTRAINT IF NOT EXISTS "
                "FOR (s:StateVariable) REQUIRE s.uid IS UNIQUE"
            )

    @property
    def is_live(self) -> bool:
        return self._driver is not None

    def close(self) -> None:
        if self._driver:
            self._driver.close()
            self._driver = None

    # ── Node upserts ───────────────────────────────────────────────────

    def upsert_component(self, node: UIComponentNode) -> None:
        """Upsert a UIComponentNode into the graph."""
        now = datetime.now(timezone.utc).isoformat()
        node_data = {
            "component_id": node.component_id,
            "name": node.name,
            "source_html_tag": node.source_html_tag,
            "semantic_purpose": node.semantic_purpose.value,
            "tailwind_classes": node.tailwind_classes,
            "children_ids": node.children_ids,
            "migration_status": node.migration_status.value,
            "raw_html_snippet": node.raw_html_snippet or "",
            "md_context": node.md_context or "",
            "updated_at": now,
        }

        if self._driver:
            self._neo4j_upsert_component(node_data, node)
        else:
            self._mock_upsert_component(node_data, node)

        logger.info("Upserted component: %s (%s)", node.name, node.component_id)

    def _neo4j_upsert_component(
        self, node_data: dict[str, Any], node: UIComponentNode
    ) -> None:
        with self._driver.session(database=self._database) as session:
            # Upsert component node
            session.run(
                """
                MERGE (c:UIComponent {component_id: $component_id})
                SET c += $props
                """,
                component_id=node.component_id,
                props=node_data,
            )

            # Upsert props and HAS_PROP edges
            for prop in node.props:
                uid = f"{node.component_id}__prop__{prop.name}"
                session.run(
                    """
                    MERGE (p:Prop {uid: $uid})
                    SET p.name = $name,
                        p.ts_type = $ts_type,
                        p.required = $required,
                        p.default_value = $default_value,
                        p.description = $description
                    WITH p
                    MATCH (c:UIComponent {component_id: $cid})
                    MERGE (c)-[:HAS_PROP]->(p)
                    """,
                    uid=uid,
                    name=prop.name,
                    ts_type=prop.resolved_type,
                    required=prop.required,
                    default_value=prop.default_value or "",
                    description=prop.description,
                    cid=node.component_id,
                )

            # Upsert state variables and HAS_STATE edges
            for sv in node.state_variables:
                uid = f"{node.component_id}__state__{sv.hook_name}"
                session.run(
                    """
                    MERGE (s:StateVariable {uid: $uid})
                    SET s.hook_name = $hook_name,
                        s.ts_type = $ts_type,
                        s.default_value = $default_value,
                        s.actions = $actions
                    WITH s
                    MATCH (c:UIComponent {component_id: $cid})
                    MERGE (c)-[:HAS_STATE]->(s)
                    """,
                    uid=uid,
                    hook_name=sv.hook_name,
                    ts_type=sv.resolved_type,
                    default_value=sv.default_value,
                    actions=sv.actions,
                    cid=node.component_id,
                )

    def _mock_upsert_component(
        self, node_data: dict[str, Any], node: UIComponentNode
    ) -> None:
        self._nodes[node.component_id] = {
            **node_data,
            "props": [p.model_dump() for p in node.props],
            "state_variables": [s.model_dump() for s in node.state_variables],
        }

    # ── Edge upserts ───────────────────────────────────────────────────

    def upsert_edge(self, edge: GraphEdge) -> None:
        """Create or update a relationship in the graph."""
        if self._driver:
            with self._driver.session(database=self._database) as session:
                session.run(
                    f"""
                    MATCH (a:UIComponent {{component_id: $src}})
                    MATCH (b:UIComponent {{component_id: $tgt}})
                    MERGE (a)-[r:{edge.relationship}]->(b)
                    SET r += $meta
                    """,
                    src=edge.source_id,
                    tgt=edge.target_id,
                    meta=edge.metadata,
                )
        else:
            self._edges.append(edge.model_dump())

        logger.debug(
            "Upserted edge: %s -[%s]-> %s",
            edge.source_id,
            edge.relationship,
            edge.target_id,
        )

    # ── Bulk operations ────────────────────────────────────────────────

    def upsert_component_map(self, cmap: ComponentMap) -> None:
        """Upsert an entire ComponentMap (all nodes + edges)."""
        for component in cmap.components:
            self.upsert_component(component)
        for edge in cmap.edges:
            self.upsert_edge(edge)
        logger.info(
            "Bulk upserted %d components and %d edges.",
            len(cmap.components),
            len(cmap.edges),
        )

    # ── Queries ────────────────────────────────────────────────────────

    def get_component(self, component_id: str) -> Optional[UIComponentNode]:
        """Retrieve a single component node by ID."""
        if self._driver:
            return self._neo4j_get_component(component_id)
        return self._mock_get_component(component_id)

    def _neo4j_get_component(self, cid: str) -> Optional[UIComponentNode]:
        with self._driver.session(database=self._database) as session:
            result = session.run(
                """
                MATCH (c:UIComponent {component_id: $cid})
                OPTIONAL MATCH (c)-[:HAS_PROP]->(p:Prop)
                OPTIONAL MATCH (c)-[:HAS_STATE]->(s:StateVariable)
                RETURN c, collect(DISTINCT p) AS props,
                       collect(DISTINCT s) AS states
                """,
                cid=cid,
            )
            record = result.single()
            if not record:
                return None
            return self._record_to_component(record)

    def _record_to_component(self, record: Any) -> UIComponentNode:
        c = dict(record["c"])
        props_raw = [dict(p) for p in record["props"] if p]
        states_raw = [dict(s) for s in record["states"] if s]
        return UIComponentNode(
            component_id=c["component_id"],
            name=c["name"],
            source_html_tag=c.get("source_html_tag", "div"),
            semantic_purpose=c.get("semantic_purpose", "container"),
            tailwind_classes=c.get("tailwind_classes", []),
            children_ids=c.get("children_ids", []),
            migration_status=c.get("migration_status", "pending"),
            raw_html_snippet=c.get("raw_html_snippet"),
            md_context=c.get("md_context"),
            props=[
                {"name": p["name"], "ts_type": p["ts_type"],
                 "required": p["required"], "description": p.get("description", "")}
                for p in props_raw
            ],
            state_variables=[
                {"hook_name": s["hook_name"], "ts_type": s["ts_type"],
                 "default_value": s["default_value"], "actions": s.get("actions", [])}
                for s in states_raw
            ],
        )

    def _mock_get_component(self, cid: str) -> Optional[UIComponentNode]:
        data = self._nodes.get(cid)
        if not data:
            return None
        return UIComponentNode(**data)

    def get_all_components(self) -> list[UIComponentNode]:
        """Retrieve all component nodes."""
        if self._driver:
            with self._driver.session(database=self._database) as session:
                result = session.run(
                    """
                    MATCH (c:UIComponent)
                    OPTIONAL MATCH (c)-[:HAS_PROP]->(p:Prop)
                    OPTIONAL MATCH (c)-[:HAS_STATE]->(s:StateVariable)
                    RETURN c, collect(DISTINCT p) AS props,
                           collect(DISTINCT s) AS states
                    """
                )
                return [self._record_to_component(r) for r in result]
        else:
            return [
                self._mock_get_component(cid)
                for cid in self._nodes
                if self._mock_get_component(cid) is not None
            ]

    def get_children(self, component_id: str) -> list[UIComponentNode]:
        """Get all child components of a given parent."""
        parent = self.get_component(component_id)
        if not parent:
            return []
        return [
            child
            for cid in parent.children_ids
            if (child := self.get_component(cid)) is not None
        ]

    def get_subgraph(self, root_id: str) -> list[UIComponentNode]:
        """BFS traversal to collect the full subtree from a root node."""
        visited: set[str] = set()
        queue = [root_id]
        result: list[UIComponentNode] = []

        while queue:
            cid = queue.pop(0)
            if cid in visited:
                continue
            visited.add(cid)
            node = self.get_component(cid)
            if node:
                result.append(node)
                queue.extend(node.children_ids)

        return result

    def update_migration_status(
        self, component_id: str, status: MigrationStatus
    ) -> None:
        """Update the migration status of a component."""
        if self._driver:
            with self._driver.session(database=self._database) as session:
                session.run(
                    """
                    MATCH (c:UIComponent {component_id: $cid})
                    SET c.migration_status = $status,
                        c.updated_at = $now
                    """,
                    cid=component_id,
                    status=status.value,
                    now=datetime.now(timezone.utc).isoformat(),
                )
        elif component_id in self._nodes:
            self._nodes[component_id]["migration_status"] = status.value

    # ── Debug / inspection ─────────────────────────────────────────────

    def dump_mock_state(self) -> dict[str, Any]:
        """Return the in-memory store contents (mock mode only)."""
        return {"nodes": self._nodes, "edges": self._edges}

    def __repr__(self) -> str:
        mode = "live" if self.is_live else "mock"
        return f"<GraphitiClient mode={mode} nodes={len(self._nodes)}>"
