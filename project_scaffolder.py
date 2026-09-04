"""
Project Scaffolder — packages CodeGenResult into a downloadable Vite project.

Creates a complete Vite + React + TypeScript + Tailwind CSS v4 project
that the user can simply extract, `npm install`, and `npm run dev`.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Optional

from memory.schemas import CodeGenResult

logger = logging.getLogger(__name__)


# ── Template strings ───────────────────────────────────────────────────────

_PACKAGE_JSON = """\
{
  "name": "migrated-react-app",
  "private": true,
  "version": "1.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "react": "18.3.1",
    "react-dom": "18.3.1"
  },
  "devDependencies": {
    "@types/react": "18.3.18",
    "@types/react-dom": "18.3.5",
    "@vitejs/plugin-react": "4.3.4",
    "autoprefixer": "10.4.20",
    "postcss": "8.4.49",
    "tailwindcss": "3.4.17",
    "typescript": "5.6.3",
    "vite": "5.4.14"
  }
}
"""

_VITE_CONFIG = """\
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [
    react(),
  ],
});
"""

_TSCONFIG_JSON = """\
{
  "files": [],
  "references": [
    { "path": "./tsconfig.app.json" }
  ]
}
"""

_TSCONFIG_APP_JSON = """\
{
  "compilerOptions": {
    "target": "ES2020",
    "useDefineForClassFields": true,
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "isolatedModules": true,
    "moduleDetection": "force",
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true,
    "noUnusedLocals": false,
    "noUnusedParameters": false,
    "noFallthroughCasesInSwitch": true
  },
  "include": ["src"]
}
"""

_INDEX_HTML = """\
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Migrated React App</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
"""

_INDEX_CSS = """\
@tailwind base;
@tailwind components;
@tailwind utilities;
"""

_POSTCSS_CONFIG = """\
export default {
  plugins: {
    tailwindcss: {},
    autoprefixer: {},
  },
};
"""

_TAILWIND_CONFIG = """\
/** @type {import('tailwindcss').Config} */
export default {
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],
  theme: {
    extend: {},
  },
  plugins: [],
};
"""

_VITE_ENV_DTS = """\
/// <reference types="vite/client" />
"""


def _build_main_tsx(root_component_name: str) -> str:
    """Generate main.tsx entry that renders the root component."""
    return f"""\
import {{ StrictMode }} from 'react';
import {{ createRoot }} from 'react-dom/client';
import './index.css';
import {{ {root_component_name} }} from './components';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <{root_component_name} />
  </StrictMode>,
);
"""


def _build_app_tsx(root_component_name: str) -> str:
    """Generate a simple App.tsx wrapper (optional, used if root isn't 'App')."""
    return f"""\
import React from 'react';
import {{ {root_component_name} }} from './components';

const App: React.FC = () => {{
  return <{root_component_name} />;
}};

export default App;
"""


# ── Main scaffolding logic ─────────────────────────────────────────────────

class ProjectScaffolder:
    """
    Packages a CodeGenResult into a complete, runnable Vite project .zip.

    Usage:
        scaffolder = ProjectScaffolder(output_dir="./output")
        zip_path = scaffolder.scaffold(result, session_id="abc123")
    """

    def __init__(self, output_dir: str = "./output") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def scaffold(
        self,
        result: CodeGenResult,
        session_id: str = "default",
        project_name: str = "migrated-react-app",
    ) -> Path:
        """
        Create a zip file containing a complete Vite project.

        Args:
            result: CodeGenResult with generated component files.
            session_id: Unique session identifier for file naming.
            project_name: Name of the root directory inside the zip.

        Returns:
            Path to the generated .zip file.
        """
        logger.info("[ProjectScaffolder] Scaffolding project for session=%s", session_id)

        # Determine root component name from generated files
        root_component_name = self._find_root_component(result)
        logger.info("[ProjectScaffolder] Root component: %s", root_component_name)

        # Create temp directory for project assembly
        tmp_dir = Path(tempfile.mkdtemp(prefix="react_scaffold_"))
        project_dir = tmp_dir / project_name

        try:
            # Build the project structure
            self._create_project_structure(project_dir, result, root_component_name)

            # Create the zip file
            zip_filename = f"{session_id}_{project_name}.zip"
            zip_path = self.output_dir / zip_filename
            self._create_zip(project_dir, zip_path, project_name)

            logger.info("[ProjectScaffolder] Zip created: %s (%d bytes)",
                        zip_path, zip_path.stat().st_size)
            return zip_path

        finally:
            # Clean up temp directory
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def scaffold_to_dir(
        self,
        result: CodeGenResult,
        target_dir: Path,
    ) -> Path:
        """
        Create a project directory (without zipping) — used by VisualValidator.

        Args:
            result: CodeGenResult with generated component files.
            target_dir: Where to write the project.

        Returns:
            Path to the project directory.
        """
        root_component_name = self._find_root_component(result)
        self._create_project_structure(target_dir, result, root_component_name)
        return target_dir

    def _find_root_component(self, result: CodeGenResult) -> str:
        """Find the root component name from the generated files."""
        # Look for 'App' first
        for f in result.files:
            if f.file_name == "App.tsx":
                return "App"

        # Fall back to the last file (topological sort puts root last)
        if result.files:
            return result.files[-1].file_name.replace(".tsx", "")

        return "App"

    def _create_project_structure(
        self,
        project_dir: Path,
        result: CodeGenResult,
        root_component_name: str,
    ) -> None:
        """Write all project files to the target directory."""
        project_dir.mkdir(parents=True, exist_ok=True)

        # Root-level config files
        (project_dir / "package.json").write_text(_PACKAGE_JSON, encoding="utf-8")
        (project_dir / "vite.config.ts").write_text(_VITE_CONFIG, encoding="utf-8")
        (project_dir / "tsconfig.json").write_text(_TSCONFIG_JSON, encoding="utf-8")
        (project_dir / "tsconfig.app.json").write_text(_TSCONFIG_APP_JSON, encoding="utf-8")
        (project_dir / "index.html").write_text(_INDEX_HTML, encoding="utf-8")
        (project_dir / "postcss.config.js").write_text(_POSTCSS_CONFIG, encoding="utf-8")
        (project_dir / "tailwind.config.js").write_text(_TAILWIND_CONFIG, encoding="utf-8")

        # src directory
        src_dir = project_dir / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        (src_dir / "index.css").write_text(_INDEX_CSS, encoding="utf-8")
        (src_dir / "vite-env.d.ts").write_text(_VITE_ENV_DTS, encoding="utf-8")
        (src_dir / "main.tsx").write_text(
            _build_main_tsx(root_component_name), encoding="utf-8"
        )

        # Components directory
        components_dir = src_dir / "components"
        components_dir.mkdir(parents=True, exist_ok=True)

        for gen_file in result.files:
            # Fix common import issues in generated code
            content = self._fix_imports(gen_file.content)
            file_path = components_dir / gen_file.file_name
            file_path.write_text(content, encoding="utf-8")

        # Barrel export index.ts
        if result.index_file:
            (components_dir / "index.ts").write_text(result.index_file, encoding="utf-8")
        else:
            # Generate barrel export from file list
            barrel = self._generate_barrel(result)
            (components_dir / "index.ts").write_text(barrel, encoding="utf-8")

        # public directory (empty placeholder)
        (project_dir / "public").mkdir(parents=True, exist_ok=True)

        # .gitignore
        gitignore = "node_modules\ndist\n.vite\n*.local\n"
        (project_dir / ".gitignore").write_text(gitignore, encoding="utf-8")

        logger.info("[ProjectScaffolder] Project structure created at %s", project_dir)

    def _fix_imports(self, content: str) -> str:
        """Fix common issues in generated component code."""
        # Fix `import { React } from 'react'` → `import React from 'react'`
        content = content.replace(
            "import { React } from 'react';",
            "import React from 'react';"
        )
        # Fix `import { React, useState } from 'react'`
        # → `import React, { useState } from 'react'`
        content = content.replace(
            "import { React, useState } from 'react';",
            "import React, { useState } from 'react';"
        )
        return content

    def _generate_barrel(self, result: CodeGenResult) -> str:
        """Generate barrel export index.ts from file list (deduplicated)."""
        import re
        lines = [
            "// Auto-generated barrel exports",
            "// Do not edit manually",
            "",
        ]
        seen: set[str] = set()
        for f in result.files:
            comp_name = f.file_name.replace(".tsx", "")
            # Defensive check for valid JS identifier syntax
            clean_name = re.sub(r"(\d+)\.(\d+)", r"\1_\2", comp_name)
            clean_name = re.sub(r"[^a-zA-Z0-9_$]", "", clean_name)
            if clean_name and clean_name[0].isdigit():
                clean_name = f"Comp{clean_name}"
            if not clean_name:
                clean_name = comp_name

            if comp_name not in seen:
                seen.add(comp_name)
                lines.append(f"export {{ {clean_name} }} from './{comp_name}';")
        return "\n".join(lines) + "\n"

    def _create_zip(
        self, source_dir: Path, zip_path: Path, root_name: str
    ) -> None:
        """Create a .zip archive from the project directory."""
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(source_dir.rglob("*")):
                if file_path.is_file():
                    arcname = root_name + "/" + str(file_path.relative_to(source_dir))
                    zf.write(file_path, arcname)
