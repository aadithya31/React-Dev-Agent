"""
CLI entrypoint for the React Migration Agent platform.

Usage:
    python main.py --html legacy.html --md context.md --output ./output
    python main.py --html legacy.html  # MD is optional
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from orchestrator import MigrationOrchestrator


def setup_logging(verbose: bool = False) -> None:
    """Configure logging for the pipeline."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s │ %(levelname)-8s │ %(name)s │ %(message)s",
        datefmt="%H:%M:%S",
    )
    # Suppress noisy third-party loggers
    logging.getLogger("neo4j").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="react-migration-agent",
        description=(
            "Multi-agent platform that migrates legacy HTML files into "
            "modular React functional components with Tailwind CSS, "
            "powered by a Graphiti/Neo4j temporal knowledge graph."
        ),
    )
    parser.add_argument(
        "--html",
        type=str,
        required=True,
        help="Path to the legacy HTML file to migrate.",
    )
    parser.add_argument(
        "--md",
        type=str,
        default=None,
        help="Path to the companion Markdown documentation file (optional).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="./output",
        help="Output directory for generated React components (default: ./output).",
    )
    parser.add_argument(
        "--neo4j-uri",
        type=str,
        default="bolt://localhost:7687",
        help="Neo4j connection URI (default: bolt://localhost:7687).",
    )
    parser.add_argument(
        "--neo4j-user",
        type=str,
        default="neo4j",
        help="Neo4j username (default: neo4j).",
    )
    parser.add_argument(
        "--neo4j-password",
        type=str,
        default="password",
        help="Neo4j password (default: password).",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose (DEBUG) logging.",
    )
    return parser.parse_args()


def main() -> int:
    """Main entrypoint."""
    args = parse_args()
    setup_logging(verbose=args.verbose)
    logger = logging.getLogger("main")

    # ── Validate inputs ────────────────────────────────────────────────
    html_path = Path(args.html)
    if not html_path.exists():
        logger.error("HTML file not found: %s", html_path)
        return 1

    html_content = html_path.read_text(encoding="utf-8")
    logger.info("Loaded HTML file: %s (%d bytes)", html_path, len(html_content))

    md_content = ""
    if args.md:
        md_path = Path(args.md)
        if not md_path.exists():
            logger.error("Markdown file not found: %s", md_path)
            return 1
        md_content = md_path.read_text(encoding="utf-8")
        logger.info("Loaded MD file: %s (%d bytes)", md_path, len(md_content))
    else:
        logger.info("No Markdown context file provided — proceeding without it.")

    # ── Run the pipeline ───────────────────────────────────────────────
    orchestrator = MigrationOrchestrator(
        output_dir=args.output,
        neo4j_uri=args.neo4j_uri,
        neo4j_user=args.neo4j_user,
        neo4j_password=args.neo4j_password,
    )

    try:
        result = asyncio.run(orchestrator.run(html_content, md_content))

        # Print summary
        summary = orchestrator.get_pipeline_summary()
        logger.info("\n📊 Pipeline Summary:")
        logger.info("   Total components: %d", summary["total_components"])
        logger.info("   Graphiti mode: %s", summary["graphiti_mode"])
        for status, count in summary["status_breakdown"].items():
            logger.info("   %s: %d", status, count)

        logger.info("\n✅ Generated %d React component files.", len(result.files))
        for f in result.files:
            logger.info("   📄 %s", f.file_path)

        return 0

    except Exception as exc:
        logger.exception("Pipeline failed: %s", exc)
        return 1

    finally:
        orchestrator.close()


if __name__ == "__main__":
    sys.exit(main())
