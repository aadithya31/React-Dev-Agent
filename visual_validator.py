"""
Visual Validator — Playwright-powered visual grounding for the Code Gen Agent.

Renders each generated React component in a headless Chromium browser,
captures screenshots, and returns visual context that grounds the code
generation output in actual rendered reality.

Flow:
1. Scaffold a temporary Vite project with the generated components
2. Install npm dependencies
3. Start the Vite dev server
4. For each component, create a test harness page and screenshot it
5. Tear down everything and return screenshot paths
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from memory.schemas import CodeGenResult, GeneratedFile

logger = logging.getLogger(__name__)

# Try to import playwright; gracefully degrade if unavailable
try:
    from playwright.async_api import async_playwright, Browser, Page

    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    logger.info("playwright not installed — visual validation disabled.")


# ── Test harness templates ─────────────────────────────────────────────────

def _build_test_harness(component_name: str) -> str:
    """Build a minimal test page that renders a single component in isolation."""
    return f"""\
import React from 'react';
import {{ createRoot }} from 'react-dom/client';
import '../index.css';
import {{ {component_name} }} from '../components';

const TestHarness: React.FC = () => {{
  return (
    <div style={{{{
      minHeight: '100vh',
      backgroundColor: '#0f172a',
      padding: '2rem',
      display: 'flex',
      alignItems: 'flex-start',
      justifyContent: 'center',
    }}}}>
      <div style={{{{ width: '100%', maxWidth: '1200px' }}}}>
        <{component_name} />
      </div>
    </div>
  );
}};

createRoot(document.getElementById('root')!).render(<TestHarness />);
"""


def _build_test_html(harness_path: str) -> str:
    """Build index.html that points to the test harness entry."""
    return f"""\
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Visual Test</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="{harness_path}"></script>
  </body>
</html>
"""


class VisualValidator:
    """
    Playwright-based visual validation engine.

    Renders generated React components in a headless browser and
    captures screenshots for visual grounding.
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
        session_id: str = "default",
        on_screenshot: Optional[callable] = None,
    ) -> dict[str, str]:
        """
        Validate generated components by rendering them in a browser.

        Args:
            result: CodeGenResult with generated component files.
            session_id: Session identifier for organizing screenshots.
            on_screenshot: Optional callback(component_name, screenshot_path)
                          called after each screenshot is captured.

        Returns:
            Dict mapping component_name → absolute screenshot file path.
        """
        if not PLAYWRIGHT_AVAILABLE:
            logger.warning("[VisualValidator] Playwright not available — skipping validation.")
            return {}

        if not result.files:
            logger.warning("[VisualValidator] No files to validate.")
            return {}

        logger.info("[VisualValidator] Starting visual validation for %d components", len(result.files))

        # Create session screenshot directory
        session_dir = self.screenshots_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)

        # Create temp project directory
        tmp_dir = Path(tempfile.mkdtemp(prefix="visual_validate_"))
        screenshots: dict[str, str] = {}

        try:
            # Scaffold the project
            from project_scaffolder import ProjectScaffolder
            scaffolder = ProjectScaffolder(output_dir=str(self.output_dir))
            scaffolder.scaffold_to_dir(result, tmp_dir)

            # Create test harness files for each component
            test_dir = tmp_dir / "src" / "__tests__"
            test_dir.mkdir(parents=True, exist_ok=True)

            component_names = []
            for gen_file in result.files:
                comp_name = gen_file.file_name.replace(".tsx", "")
                component_names.append(comp_name)
                harness_content = _build_test_harness(comp_name)
                harness_path = test_dir / f"test_{comp_name}.tsx"
                harness_path.write_text(harness_content, encoding="utf-8")

            # Install dependencies (run in thread to avoid blocking the event loop)
            logger.info("[VisualValidator] Installing npm dependencies...")
            install_proc = await asyncio.to_thread(
                subprocess.run,
                ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund"],
                cwd=tmp_dir,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if install_proc.returncode != 0:
                logger.error("[VisualValidator] npm install failed: %s", install_proc.stderr[:500])
                return {}

            logger.info("[VisualValidator] npm install complete.")

            # Start Vite dev server
            dev_server = subprocess.Popen(
                ["npx", "vite", "--port", "5199", "--strictPort"],
                cwd=tmp_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                preexec_fn=os.setsid,
            )

            try:
                # Wait for server to be ready (poll in thread to avoid blocking)
                server_ready = await asyncio.to_thread(
                    self._wait_for_server, "http://localhost:5199", 30
                )
                if not server_ready:
                    logger.error("[VisualValidator] Vite dev server failed to start.")
                    return {}

                logger.info("[VisualValidator] Vite dev server running on port 5199.")

                # Launch Playwright and capture screenshots (async)
                screenshots = await self._capture_screenshots(
                    tmp_dir, component_names, session_dir, on_screenshot
                )

            finally:
                # Kill the dev server process group
                try:
                    os.killpg(os.getpgid(dev_server.pid), signal.SIGTERM)
                    dev_server.wait(timeout=5)
                except Exception:
                    try:
                        os.killpg(os.getpgid(dev_server.pid), signal.SIGKILL)
                    except Exception:
                        pass

        except Exception as exc:
            logger.exception("[VisualValidator] Validation failed: %s", exc)

        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        logger.info(
            "[VisualValidator] Captured %d/%d screenshots.",
            len(screenshots),
            len(result.files),
        )
        return screenshots

    async def _capture_screenshots(
        self,
        project_dir: Path,
        component_names: list[str],
        session_dir: Path,
        on_screenshot: Optional[callable] = None,
    ) -> dict[str, str]:
        """Use Playwright (async API) to render and screenshot each component."""
        screenshots: dict[str, str] = {}

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                viewport={"width": self.viewport_width, "height": self.viewport_height}
            )

            for comp_name in component_names:
                try:
                    screenshot_path = await self._screenshot_component(
                        context, project_dir, comp_name, session_dir
                    )
                    if screenshot_path:
                        screenshots[comp_name] = str(screenshot_path)
                        if on_screenshot:
                            on_screenshot(comp_name, str(screenshot_path))
                        logger.info("[VisualValidator] ✓ %s → %s", comp_name, screenshot_path.name)
                except Exception as exc:
                    logger.warning(
                        "[VisualValidator] ✗ %s — screenshot failed: %s", comp_name, exc
                    )

            await context.close()
            await browser.close()

        return screenshots

    async def _screenshot_component(
        self,
        context: Any,
        project_dir: Path,
        comp_name: str,
        session_dir: Path,
    ) -> Optional[Path]:
        """Render a single component and take a screenshot."""
        page = await context.new_page()

        try:
            # Modify index.html to point to this component's test harness
            test_harness_path = f"/src/__tests__/test_{comp_name}.tsx"
            index_html = _build_test_html(test_harness_path)
            (project_dir / "index.html").write_text(index_html, encoding="utf-8")

            # Navigate to the dev server
            await page.goto("http://localhost:5199", wait_until="networkidle", timeout=self.timeout_ms)

            # Wait a bit for React to render
            await page.wait_for_timeout(1500)

            # Take screenshot
            screenshot_file = session_dir / f"{comp_name}.png"
            await page.screenshot(path=str(screenshot_file), full_page=True)

            return screenshot_file

        except Exception as exc:
            logger.warning("[VisualValidator] Screenshot failed for %s: %s", comp_name, exc)
            return None

        finally:
            await page.close()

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
