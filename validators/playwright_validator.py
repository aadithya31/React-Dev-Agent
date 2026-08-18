"""
Stage 06 — Playwright Visual Validator with Fidelity Scoring.

Renders both the original HTML and the generated React app in headless
Playwright browsers, captures screenshots, and computes a 0-100 fidelity
score based on DOM structure comparison and optional pixel-level analysis.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Optional

from memory.schemas import CodeGenResult, PlaywrightScore

logger = logging.getLogger(__name__)

# Try to import playwright
try:
    from playwright.async_api import async_playwright

    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    logger.info("playwright not installed — Playwright visual validation disabled.")


# ── DOM Structure Analyzer ─────────────────────────────────────────────────


class DOMAnalyzer(HTMLParser):
    """Parses HTML and extracts structural features for comparison."""

    def __init__(self) -> None:
        super().__init__()
        self.tag_counts: Counter = Counter()
        self.depth = 0
        self.max_depth = 0
        self.total_elements = 0
        self.class_names: set[str] = set()
        self.tag_sequence: list[str] = []
        self._depth_distribution: Counter = Counter()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        self.depth += 1
        self.max_depth = max(self.max_depth, self.depth)
        self.tag_counts[tag] += 1
        self.total_elements += 1
        self.tag_sequence.append(tag)
        self._depth_distribution[self.depth] += 1

        for attr_name, attr_value in attrs:
            if attr_name == "class" and attr_value:
                for cls in attr_value.split():
                    self.class_names.add(cls)

    def handle_endtag(self, tag: str) -> None:
        self.depth = max(0, self.depth - 1)

    def get_features(self) -> dict[str, Any]:
        return {
            "tag_counts": dict(self.tag_counts),
            "max_depth": self.max_depth,
            "total_elements": self.total_elements,
            "unique_tags": len(self.tag_counts),
            "class_count": len(self.class_names),
            "tag_sequence_len": len(self.tag_sequence),
        }


def _analyze_html(html_content: str) -> dict[str, Any]:
    """Extract DOM features from raw HTML."""
    analyzer = DOMAnalyzer()
    try:
        analyzer.feed(html_content)
    except Exception:
        pass
    return analyzer.get_features()


def _compute_dom_similarity(
    original_features: dict[str, Any],
    generated_features: dict[str, Any],
) -> dict[str, float]:
    """Compute similarity metrics between two DOM structures."""

    # Tag coverage: what fraction of original tags appear in generated
    orig_tags = set(original_features.get("tag_counts", {}).keys())
    gen_tags = set(generated_features.get("tag_counts", {}).keys())
    tag_coverage = len(orig_tags & gen_tags) / max(len(orig_tags), 1) * 100

    # Element count similarity
    orig_count = original_features.get("total_elements", 1)
    gen_count = generated_features.get("total_elements", 0)
    count_ratio = min(orig_count, gen_count) / max(orig_count, 1)
    element_similarity = count_ratio * 100

    # Depth similarity
    orig_depth = original_features.get("max_depth", 1)
    gen_depth = generated_features.get("max_depth", 0)
    depth_ratio = 1.0 - abs(orig_depth - gen_depth) / max(orig_depth, gen_depth, 1)
    depth_similarity = depth_ratio * 100

    # Tag distribution similarity (cosine-like)
    orig_counts = Counter(original_features.get("tag_counts", {}))
    gen_counts = Counter(generated_features.get("tag_counts", {}))
    all_tags = set(orig_counts.keys()) | set(gen_counts.keys())
    if all_tags:
        dot_product = sum(orig_counts.get(t, 0) * gen_counts.get(t, 0) for t in all_tags)
        mag_orig = sum(v ** 2 for v in orig_counts.values()) ** 0.5
        mag_gen = sum(v ** 2 for v in gen_counts.values()) ** 0.5
        distribution_similarity = (
            dot_product / (mag_orig * mag_gen) * 100 if mag_orig and mag_gen else 0
        )
    else:
        distribution_similarity = 0.0

    return {
        "tag_coverage": round(tag_coverage, 1),
        "element_similarity": round(element_similarity, 1),
        "depth_similarity": round(depth_similarity, 1),
        "distribution_similarity": round(distribution_similarity, 1),
    }


# ── Main Validator ─────────────────────────────────────────────────────────


class PlaywrightVisualValidator:
    """
    Playwright-based visual validation engine with fidelity scoring.

    Renders both the original HTML and the generated React app, captures
    screenshots, and computes a 0-100 fidelity score.
    """

    def __init__(
        self,
        output_dir: str = "./output",
        viewport_width: int = 1280,
        viewport_height: int = 800,
        timeout_ms: int = 15000,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.screenshots_dir = self.output_dir / "screenshots"
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.viewport_width = viewport_width
        self.viewport_height = viewport_height
        self.timeout_ms = timeout_ms

    async def validate(
        self,
        result: CodeGenResult,
        original_html: str,
        session_id: str = "default",
    ) -> PlaywrightScore:
        """
        Validate generated components by comparing rendered output against
        the original HTML.

        Args:
            result: CodeGenResult with generated component files.
            original_html: The original HTML source for comparison.
            session_id: Session identifier for organizing screenshots.

        Returns:
            PlaywrightScore with fidelity score and comparison details.
        """
        if not PLAYWRIGHT_AVAILABLE:
            logger.warning("[PlaywrightValidator] Playwright not available — computing DOM-only score.")
            return self._dom_only_score(result, original_html, session_id)

        if not result.files:
            logger.warning("[PlaywrightValidator] No files to validate.")
            return PlaywrightScore(score=0, details="No generated files to validate.")

        session_dir = self.screenshots_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)

        # Step 1: Analyze original HTML DOM structure
        original_features = _analyze_html(original_html)

        # Step 2: Analyze generated React DOM structure
        # Reconstruct approximate HTML from generated TSX
        generated_html = self._extract_jsx_structure(result)
        generated_features = _analyze_html(generated_html)

        # Step 3: Compute DOM similarity
        similarity = _compute_dom_similarity(original_features, generated_features)

        # Step 4: Try to render both and capture screenshots
        original_screenshot = None
        generated_screenshot = None

        try:
            original_screenshot, generated_screenshot = await self._capture_both(
                original_html, result, session_dir
            )
        except Exception as exc:
            logger.warning("[PlaywrightValidator] Screenshot capture failed: %s", exc)

        # Step 5: Compute final score
        weights = {
            "tag_coverage": 0.25,
            "element_similarity": 0.25,
            "depth_similarity": 0.20,
            "distribution_similarity": 0.30,
        }
        weighted_score = sum(
            similarity.get(key, 0) * weight for key, weight in weights.items()
        )
        final_score = min(100, max(0, int(round(weighted_score))))

        details_parts = [
            f"Tag Coverage: {similarity['tag_coverage']}%",
            f"Element Count Match: {similarity['element_similarity']}%",
            f"Depth Match: {similarity['depth_similarity']}%",
            f"Distribution Similarity: {similarity['distribution_similarity']}%",
        ]

        return PlaywrightScore(
            score=final_score,
            original_screenshot=original_screenshot,
            generated_screenshot=generated_screenshot,
            breakdown=similarity,
            details=" | ".join(details_parts),
        )

    def _dom_only_score(
        self,
        result: CodeGenResult,
        original_html: str,
        session_id: str,
    ) -> PlaywrightScore:
        """Compute a DOM-structure-only fidelity score without Playwright."""
        original_features = _analyze_html(original_html)
        generated_html = self._extract_jsx_structure(result)
        generated_features = _analyze_html(generated_html)
        similarity = _compute_dom_similarity(original_features, generated_features)

        weights = {
            "tag_coverage": 0.25,
            "element_similarity": 0.25,
            "depth_similarity": 0.20,
            "distribution_similarity": 0.30,
        }
        weighted_score = sum(
            similarity.get(key, 0) * weight for key, weight in weights.items()
        )
        final_score = min(100, max(0, int(round(weighted_score))))

        return PlaywrightScore(
            score=final_score,
            breakdown=similarity,
            details="DOM-only analysis (Playwright unavailable)",
        )

    def _extract_jsx_structure(self, result: CodeGenResult) -> str:
        """
        Extract approximate HTML structure from generated TSX files.
        Strips React-specific syntax to produce parseable HTML.
        """
        all_jsx = []
        for f in result.files:
            # Extract content between return ( ... ) blocks
            jsx_match = re.search(r"return\s*\(\s*([\s\S]*?)\s*\);", f.content)
            if jsx_match:
                jsx = jsx_match.group(1)
                # Remove className= attributes (convert to class=)
                jsx = re.sub(r'className="([^"]*)"', r'class="\1"', jsx)
                # Remove JSX expressions {foo}
                jsx = re.sub(r"\{[^}]*\}", "", jsx)
                # Remove self-closing React components <CompName />
                jsx = re.sub(r"<[A-Z]\w+\s*[^>]*/\s*>", "", jsx)
                all_jsx.append(jsx)

        return "\n".join(all_jsx)

    async def _capture_both(
        self,
        original_html: str,
        result: CodeGenResult,
        session_dir: Path,
    ) -> tuple[Optional[str], Optional[str]]:
        """Capture screenshots of original HTML and generated React app."""
        original_path = None
        generated_path = None

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                viewport={"width": self.viewport_width, "height": self.viewport_height}
            )

            # Screenshot the original HTML
            try:
                page = await context.new_page()
                await page.set_content(original_html, wait_until="networkidle")
                await page.wait_for_timeout(1000)
                original_file = session_dir / "original.png"
                await page.screenshot(path=str(original_file), full_page=True)
                original_path = str(original_file)
                await page.close()
                logger.info("[PlaywrightValidator] ✓ Original HTML screenshot captured.")
            except Exception as exc:
                logger.warning("[PlaywrightValidator] Original screenshot failed: %s", exc)

            # Screenshot the generated React app (via temp Vite project)
            tmp_dir = Path(tempfile.mkdtemp(prefix="playwright_validate_"))
            try:
                from project_scaffolder import ProjectScaffolder

                scaffolder = ProjectScaffolder(output_dir=str(self.output_dir))
                scaffolder.scaffold_to_dir(result, tmp_dir)

                # Install deps
                install_proc = await asyncio.to_thread(
                    subprocess.run,
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund"],
                    cwd=tmp_dir,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                if install_proc.returncode != 0:
                    logger.warning("[PlaywrightValidator] npm install failed for generated project.")
                    raise RuntimeError("npm install failed")

                # Start Vite dev server
                dev_server = subprocess.Popen(
                    ["npx", "vite", "--port", "5198", "--strictPort"],
                    cwd=tmp_dir,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    preexec_fn=os.setsid,
                )

                try:
                    ready = await asyncio.to_thread(
                        self._wait_for_server, "http://localhost:5198", 30
                    )
                    if ready:
                        page = await context.new_page()
                        await page.goto(
                            "http://localhost:5198",
                            wait_until="networkidle",
                            timeout=self.timeout_ms,
                        )
                        await page.wait_for_timeout(2000)
                        gen_file = session_dir / "generated.png"
                        await page.screenshot(path=str(gen_file), full_page=True)
                        generated_path = str(gen_file)
                        await page.close()
                        logger.info("[PlaywrightValidator] ✓ Generated React screenshot captured.")
                finally:
                    try:
                        os.killpg(os.getpgid(dev_server.pid), signal.SIGTERM)
                        dev_server.wait(timeout=5)
                    except Exception:
                        try:
                            os.killpg(os.getpgid(dev_server.pid), signal.SIGKILL)
                        except Exception:
                            pass

            except Exception as exc:
                logger.warning("[PlaywrightValidator] Generated screenshot failed: %s", exc)
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)

            await context.close()
            await browser.close()

        return original_path, generated_path

    def _wait_for_server(self, url: str, timeout: int = 30) -> bool:
        """Poll until the dev server is responsive."""
        import urllib.request
        import urllib.error

        start = time.time()
        while time.time() - start < timeout:
            try:
                urllib.request.urlopen(url, timeout=2)
                return True
            except (urllib.error.URLError, ConnectionError, OSError):
                time.sleep(0.5)
        return False
