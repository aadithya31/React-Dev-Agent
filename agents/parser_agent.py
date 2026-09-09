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
import base64
import zipfile
import io
from typing import Any

from html.parser import HTMLParser
from langfuse import observe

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
        self.tree: dict[str, Any] = {"tag": "root", "children": [], "attrs": {}, "depth": -1, "raw_html": "", "text_content": ""}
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
            "raw_html": "",
            "text_content": "",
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

    @staticmethod
    def reconstruct_html(node: dict[str, Any], max_depth: int = 50) -> str:
        """Reconstruct HTML string from a parsed tree node (including children)."""
        if max_depth <= 0:
            return ""
        tag = node.get("tag", "")
        if tag == "root":
            return "".join(
                _DOMTreeBuilder.reconstruct_html(c, max_depth - 1)
                for c in node.get("children", [])
            )

        attrs = node.get("attrs", {})
        attr_str = ""
        if attrs:
            parts = []
            for k, v in attrs.items():
                if v:
                    parts.append(f'{k}="{v}"')
                else:
                    parts.append(k)
            attr_str = " " + " ".join(parts) if parts else ""

        text = node.get("text", "")
        children_html = "".join(
            _DOMTreeBuilder.reconstruct_html(c, max_depth - 1)
            for c in node.get("children", [])
        )

        void_tags = _DOMTreeBuilder.VOID_ELEMENTS
        if tag.lower() in void_tags:
            return f"<{tag}{attr_str} />"

        inner = children_html if children_html else text
        return f"<{tag}{attr_str}>{inner}</{tag}>"

    @staticmethod
    def extract_text_content(node: dict[str, Any], max_depth: int = 50) -> str:
        """Extract all plain text content from a subtree."""
        if max_depth <= 0:
            return ""
        parts: list[str] = []
        text = node.get("text", "").strip()
        if text and not node.get("children"):
            parts.append(text)
        for child in node.get("children", []):
            child_text = _DOMTreeBuilder.extract_text_content(child, max_depth - 1)
            if child_text:
                parts.append(child_text)
        return " ".join(parts)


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

    @observe(as_type="span")
    def run(self, req: Any) -> ParsedStructure:
        """Execute the parsing pipeline."""
        logger.info("[%s] Starting structural parsing...", self.name)

        all_html_elements = []
        all_md_sections = []
        synthetic_tree = {"tag": "root", "children": [], "attrs": {}, "depth": -1}
        
        raw_html_files = {}
        raw_md_files = {}
        
        pairs = req.pairs
        
        if req.zip_data:
            logger.info("[%s] Unpacking ZIP data...", self.name)
            zip_bytes = base64.b64decode(req.zip_data)
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
                files_map = {}
                for name in z.namelist():
                    if name.endswith('.html') or name.endswith('.htm'):
                        base = name.rsplit('.', 1)[0]
                        if base not in files_map: files_map[base] = {"html": "", "md": ""}
                        files_map[base]["html"] = z.read(name).decode("utf-8")
                    elif name.endswith('.md'):
                        base = name.rsplit('.', 1)[0]
                        if base not in files_map: files_map[base] = {"html": "", "md": ""}
                        files_map[base]["md"] = z.read(name).decode("utf-8")
                
                # Convert dict to mock pair objects
                class ZipPair:
                    def __init__(self, html, md):
                        self.html_content = html
                        self.md_content = md
                        self.comment = ""
                pairs = [ZipPair(c["html"], c["md"]) for c in files_map.values() if c["html"]]

        for idx, pair in enumerate(pairs):
            html_content = pair.html_content
            md_content = pair.md_content
            if pair.comment:
                md_content = f"## Page Comment\n{pair.comment}\n\n{md_content}"
            
            fname = f"file_{idx}"
            raw_html_files[fname] = html_content
            raw_md_files[fname] = md_content

            builder = _DOMTreeBuilder()
            builder.feed(html_content)
            
            all_html_elements.extend(builder.elements)
            synthetic_tree["children"].extend(builder.tree.get("children", []))
            
            all_md_sections.extend(_parse_markdown(md_content))

        if req.global_comment:
            all_md_sections.insert(0, {
                "heading": "Global Context",
                "content": req.global_comment,
                "level": "1"
            })

        logger.info(
            "[%s] Extracted %d HTML elements and %d MD sections.", 
            self.name, len(all_html_elements), len(all_md_sections)
        )

        result = ParsedStructure(
            html_elements=all_html_elements,
            md_sections=all_md_sections,
            dom_tree=synthetic_tree,
            raw_html="\n".join(raw_html_files.values()),
            raw_md="\n".join(raw_md_files.values()),
            raw_html_files=raw_html_files,
            raw_md_files=raw_md_files,
            global_comment=req.global_comment,
        )

        logger.info("[%s] Parsing complete.", self.name)
        return result
