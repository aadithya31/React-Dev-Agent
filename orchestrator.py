"""
Orchestrator — End-to-end multi-agent migration pipeline.

Coordinates the sequential execution of:
1. ParserAgent     → ParsedStructure
2. ComponentAgent  → ComponentMap  (+ Graphiti upsert)
3. CodeGenAgent    → CodeGenResult (generated .tsx files)

The orchestrator manages the Graphiti memory layer lifecycle and
writes generated files to the output directory.
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Optional

from agents.parser_agent import ParserAgent
from agents.component_agent import ComponentAgent
from agents.code_gen_agent import CodeGenAgent
from memory.graphiti_client import GraphitiClient
from memory.schemas import CodeGenResult, ComponentMap, MigrationStatus, ParsedStructure

logger = logging.getLogger(__name__)


class MigrationOrchestrator:
    """
    Coordinates the three-agent migration pipeline.

    Usage:
        orchestrator = MigrationOrchestrator(output_dir="./output")
        result = orchestrator.run(html_content, md_content)
    """

    def __init__(
        self,
        output_dir: str = "./output",
        neo4j_uri: str = "bolt://localhost:7687",
        neo4j_user: str = "neo4j",
        neo4j_password: str = "password",
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Initialize the memory layer
        self.graphiti = GraphitiClient(
            uri=neo4j_uri,
            user=neo4j_user,
            password=neo4j_password,
        )

        # Initialize agents
        self.parser_agent = ParserAgent()
        self.component_agent = ComponentAgent()
        self.code_gen_agent = CodeGenAgent(graphiti=self.graphiti)

        logger.info(
            "MigrationOrchestrator initialized (output=%s, graphiti=%s)",
            self.output_dir,
            self.graphiti,
        )

    async def run(self, html_content: str, md_content: str = "") -> CodeGenResult:
        """
        Execute the full migration pipeline.

        Args:
            html_content: Raw legacy HTML string.
            md_content: Companion Markdown documentation string.

        Returns:
            CodeGenResult with all generated component files.
        """
        logger.info("=" * 60)
        logger.info("MIGRATION PIPELINE STARTED")
        logger.info("=" * 60)

        # ── Stage 1: Structural Parsing ────────────────────────────────
        logger.info("\n[Stage 1/3] Running Structural Parsing Agent...")
        parsed: ParsedStructure = self.parser_agent.run(html_content, md_content)
        logger.info(
            "  → Extracted %d HTML elements, %d MD sections",
            len(parsed.html_elements),
            len(parsed.md_sections),
        )

        # ── Stage 2: Component Identification ─────────────────────────
        logger.info("\n[Stage 2/3] Running Component Identification Agent...")
        component_map: ComponentMap = self.component_agent.run(parsed)
        logger.info(
            "  → Identified %d components, root=%s",
            len(component_map.components),
            component_map.root_component_id,
        )

        # Persist to Graphiti memory layer
        logger.info("  → Upserting component map to Graphiti...")
        self.graphiti.upsert_component_map(component_map)

        # ── Stage 3: React Code Generation ─────────────────────────────
        logger.info("\n[Stage 3/3] Running React Code Generation Agent...")
        if not component_map.root_component_id:
            logger.error("No root component identified. Aborting code generation.")
            return CodeGenResult()

        result: CodeGenResult = await self.code_gen_agent.run(
            component_map.root_component_id
        )
        logger.info("  → Generated %d component files", len(result.files))

        # ── Write output files ─────────────────────────────────────────
        self._write_output(result)

        logger.info("\n" + "=" * 60)
        logger.info("MIGRATION PIPELINE COMPLETE")
        logger.info("Output directory: %s", self.output_dir.resolve())
        logger.info("=" * 60)

        return result

    def _write_output(self, result: CodeGenResult) -> None:
        """Write generated files to the output directory."""
        components_dir = self.output_dir / "components"
        components_dir.mkdir(parents=True, exist_ok=True)

        for gen_file in result.files:
            file_path = self.output_dir / gen_file.file_path
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(gen_file.content, encoding="utf-8")
            logger.info("  Written: %s", file_path)

        # Write barrel export
        if result.index_file:
            index_path = components_dir / "index.ts"
            index_path.write_text(result.index_file, encoding="utf-8")
            logger.info("  Written: %s", index_path)

    def get_pipeline_summary(self) -> dict:
        """Return a summary of the current graph state."""
        components = self.graphiti.get_all_components()
        status_counts: dict[str, int] = {}
        for comp in components:
            status = comp.migration_status.value
            status_counts[status] = status_counts.get(status, 0) + 1

        return {
            "total_components": len(components),
            "status_breakdown": status_counts,
            "graphiti_mode": "live" if self.graphiti.is_live else "mock",
        }

    def close(self) -> None:
        """Clean up resources."""
        self.graphiti.close()
        logger.info("Orchestrator shut down.")
