"""
Agent 1 — Structural Parsing Agent.

Ingests raw HTML and companion Markdown context, extracting:
- A flat list of DOM elements with attributes, classes, and depth info
- Parsed Markdown sections (heading → content pairs)
- A nested DOM tree preserving parent-child hierarchy

The output is a `ParsedStructure` artifact consumed by Agent 2.
"""

from __future__ import annotations

import logging
import re
from html.parser import HTMLParser
from typing import Any

from memory.schemas import ParsedStructure

logger = logging.getLogger(__name__)


# ── HTML Parser ────────────────────────────────────────────────────────────

class _DOMTreeBuilder(HTMLParser):
    """Custom HTML parser that builds both a flat element list and a nested tree."""

    VOID_ELEMENTS = frozenset({
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    })

    def __init__(self) -> None:
        super().__init__()
        self.elements: list[dict[str, Any]] = []
        self.tree: dict[str, Any] = {"tag": "root", "children": [], "attrs": {}, "depth": -1}
        self._stack: list[dict[str, Any]] = [self.tree]
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_dict = {k: v or "" for k, v in attrs}
        classes = attr_dict.get("class", "").split() if "class" in attr_dict else []
        element_id = attr_dict.get("id", "")

        node: dict[str, Any] = {
            "tag": tag,
            "attrs": attr_dict,
            "classes": classes,
            "id": element_id,
            "depth": self._depth,
            "text": "",
            "children": [],
        }

        # Flat list entry
        self.elements.append({
            "tag": tag,
            "attrs": attr_dict,
            "classes": classes,
            "id": element_id,
            "depth": self._depth,
            "text": "",
        })

        # Tree construction
        self._stack[-1]["children"].append(node)

        if tag.lower() not in self.VOID_ELEMENTS:
            self._stack.append(node)
            self._depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() not in self.VOID_ELEMENTS and self._depth > 0:
            self._stack.pop()
            self._depth -= 1

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text and self.elements:
            self.elements[-1]["text"] = text
            if self._stack:
                self._stack[-1]["text"] = text


# ── Markdown Parser ───────────────────────────────────────────────────────

def _parse_markdown(md_text: str) -> list[dict[str, str]]:
    """Split Markdown into sections by headings."""
    sections: list[dict[str, str]] = []
    current_heading = "Introduction"
    current_content: list[str] = []

    for line in md_text.splitlines():
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading_match:
            if current_content:
                sections.append({
                    "heading": current_heading,
                    "content": "\n".join(current_content).strip(),
                    "level": str(len(heading_match.group(1))),
                })
            current_heading = heading_match.group(2).strip()
            current_content = []
        else:
            current_content.append(line)

    if current_content:
        sections.append({
            "heading": current_heading,
            "content": "\n".join(current_content).strip(),
            "level": "1",
        })

    return sections


# ── Parser Agent ───────────────────────────────────────────────────────────

class ParserAgent:
    """
    Structural Parsing Agent (Agent 1).

    Responsibilities:
    1. Parse raw HTML into a flat element list and nested DOM tree.
    2. Parse companion Markdown into heading→content sections.
    3. Package everything into a ParsedStructure for downstream agents.
    """

    def __init__(self) -> None:
        self.name = "ParserAgent"

    def run(self, html_content: str, md_content: str) -> ParsedStructure:
        """Execute the parsing pipeline."""
        logger.info("[%s] Starting structural parsing...", self.name)

        # Parse HTML
        builder = _DOMTreeBuilder()
        builder.feed(html_content)
        html_elements = builder.elements
        dom_tree = builder.tree

        logger.info(
            "[%s] Extracted %d HTML elements.", self.name, len(html_elements)
        )

        # Parse Markdown
        md_sections = _parse_markdown(md_content)
        logger.info(
            "[%s] Extracted %d Markdown sections.", self.name, len(md_sections)
        )

        result = ParsedStructure(
            html_elements=html_elements,
            md_sections=md_sections,
            dom_tree=dom_tree,
            raw_html=html_content,
            raw_md=md_content,
        )

        logger.info("[%s] Parsing complete.", self.name)
        return result
