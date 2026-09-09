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

        # Step 5: Compute visual similarity if screenshots exist
        visual_similarity = {}
        if original_screenshot and generated_screenshot:
            visual_similarity = self._compute_visual_similarity(
                original_screenshot, generated_screenshot
            )

        # Step 6: Compute final score (blended DOM + visual)
        if visual_similarity:
            # When we have screenshots, visual comparison is more important
            weights = {
                "tag_coverage": 0.10,
                "element_similarity": 0.10,
                "depth_similarity": 0.05,
                "distribution_similarity": 0.05,
                "ssim_score": 0.40,
                "color_similarity": 0.15,
                "layout_similarity": 0.15,
            }
            all_scores = {**similarity, **visual_similarity}
        else:
            # DOM-only fallback
            weights = {
                "tag_coverage": 0.25,
                "element_similarity": 0.25,
                "depth_similarity": 0.20,
                "distribution_similarity": 0.30,
            }
            all_scores = similarity

        weighted_score = sum(
            all_scores.get(key, 0) * weight for key, weight in weights.items()
        )
        final_score = min(100, max(0, int(round(weighted_score))))

        details_parts = [
            f"Tag Coverage: {similarity['tag_coverage']}%",
            f"Element Count Match: {similarity['element_similarity']}%",
            f"Depth Match: {similarity['depth_similarity']}%",
            f"Distribution Similarity: {similarity['distribution_similarity']}%",
        ]
        if visual_similarity:
            details_parts.extend([
                f"SSIM: {visual_similarity.get('ssim_score', 0):.1f}%",
                f"Color Match: {visual_similarity.get('color_similarity', 0):.1f}%",
                f"Layout Match: {visual_similarity.get('layout_similarity', 0):.1f}%",
            ])

        return PlaywrightScore(
            score=final_score,
            original_screenshot=original_screenshot,
            generated_screenshot=generated_screenshot,
            breakdown={**similarity, **visual_similarity},
            details=" | ".join(details_parts),
        )

    def _compute_visual_similarity(
        self,
        original_path: str,
        generated_path: str,
    ) -> dict[str, float]:
        """
        Compute visual similarity between two screenshot images.

        Returns dict with:
        - ssim_score: Structural Similarity Index (0-100)
        - color_similarity: Color histogram correlation (0-100)
        - layout_similarity: Edge/layout structure comparison (0-100)
        """
        try:
            from PIL import Image
            import numpy as np
        except ImportError:
            logger.warning("[PlaywrightValidator] Pillow/numpy not available — skipping visual comparison.")
            return {}

        try:
            # Load and normalize images to same size
            img_orig = Image.open(original_path).convert("RGB")
            img_gen = Image.open(generated_path).convert("RGB")

            # Resize both to same dimensions (use the smaller of the two)
            target_w = min(img_orig.width, img_gen.width, self.viewport_width)
            target_h = min(img_orig.height, img_gen.height)
            # Use reasonable max height
            target_h = min(target_h, 4000)

            img_orig = img_orig.resize((target_w, target_h), Image.Resampling.LANCZOS)
            img_gen = img_gen.resize((target_w, target_h), Image.Resampling.LANCZOS)

            arr_orig = np.array(img_orig, dtype=np.float64)
            arr_gen = np.array(img_gen, dtype=np.float64)

            # 1. SSIM computation
            ssim_score = self._compute_ssim(arr_orig, arr_gen)

            # 2. Color histogram similarity
            color_similarity = self._compute_color_histogram_similarity(arr_orig, arr_gen)

            # 3. Layout similarity (edge-based)
            layout_similarity = self._compute_layout_similarity(arr_orig, arr_gen)

            logger.info(
                "[PlaywrightValidator] Visual scores — SSIM: %.1f%%, Color: %.1f%%, Layout: %.1f%%",
                ssim_score, color_similarity, layout_similarity,
            )

            return {
                "ssim_score": round(ssim_score, 1),
                "color_similarity": round(color_similarity, 1),
                "layout_similarity": round(layout_similarity, 1),
            }

        except Exception as exc:
            logger.warning("[PlaywrightValidator] Visual comparison failed: %s", exc)
            return {}

    @staticmethod
    def _compute_ssim(img1: "np.ndarray", img2: "np.ndarray") -> float:
        """Compute simplified SSIM between two images (0-100 scale)."""
        import numpy as np

        # Convert to grayscale for SSIM
        gray1 = np.mean(img1, axis=2)
        gray2 = np.mean(img2, axis=2)

        # SSIM constants
        C1 = (0.01 * 255) ** 2
        C2 = (0.03 * 255) ** 2

        mu1 = gray1.mean()
        mu2 = gray2.mean()
        sigma1_sq = gray1.var()
        sigma2_sq = gray2.var()
        sigma12 = np.mean((gray1 - mu1) * (gray2 - mu2))

        ssim = ((2 * mu1 * mu2 + C1) * (2 * sigma12 + C2)) / (
            (mu1 ** 2 + mu2 ** 2 + C1) * (sigma1_sq + sigma2_sq + C2)
        )

        # Try block-based SSIM for better accuracy
        try:
            from skimage.metrics import structural_similarity
            ssim_full, _ = structural_similarity(gray1, gray2, full=True)
            return float(ssim_full) * 100
        except ImportError:
            pass

        return max(0, min(100, float(ssim) * 100))

    @staticmethod
    def _compute_color_histogram_similarity(img1: "np.ndarray", img2: "np.ndarray") -> float:
        """Compare color distributions between two images."""
        import numpy as np

        similarity_scores = []
        for channel in range(3):  # R, G, B
            hist1, _ = np.histogram(img1[:, :, channel].ravel(), bins=64, range=(0, 256))
            hist2, _ = np.histogram(img2[:, :, channel].ravel(), bins=64, range=(0, 256))

            # Normalize
            hist1 = hist1.astype(np.float64) / (hist1.sum() + 1e-10)
            hist2 = hist2.astype(np.float64) / (hist2.sum() + 1e-10)

            # Bhattacharyya coefficient (1 = identical, 0 = completely different)
            bc = np.sum(np.sqrt(hist1 * hist2))
            similarity_scores.append(bc)

        return float(np.mean(similarity_scores)) * 100

    @staticmethod
    def _compute_layout_similarity(img1: "np.ndarray", img2: "np.ndarray") -> float:
        """Compare layout structure using edge detection."""
        import numpy as np

        def simple_edge_detect(img: "np.ndarray") -> "np.ndarray":
            """Simple Sobel-like edge detection."""
            gray = np.mean(img, axis=2)
            # Horizontal edges
            dx = np.abs(np.diff(gray, axis=1))
            # Vertical edges
            dy = np.abs(np.diff(gray, axis=0))

            # Pad to original size
            dx = np.pad(dx, ((0, 0), (0, 1)), mode="constant")
            dy = np.pad(dy, ((0, 1), (0, 0)), mode="constant")

            return dx + dy

        edges1 = simple_edge_detect(img1)
        edges2 = simple_edge_detect(img2)

        # Normalize edges
        edges1 = edges1 / (edges1.max() + 1e-10)
        edges2 = edges2 / (edges2.max() + 1e-10)

        # Correlation of edge maps
        flat1 = edges1.ravel()
        flat2 = edges2.ravel()

        # Cosine similarity
        dot = np.dot(flat1, flat2)
        mag1 = np.linalg.norm(flat1)
        mag2 = np.linalg.norm(flat2)

        if mag1 > 0 and mag2 > 0:
            cosine_sim = dot / (mag1 * mag2)
        else:
            cosine_sim = 0.0

        return max(0, min(100, float(cosine_sim) * 100))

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
