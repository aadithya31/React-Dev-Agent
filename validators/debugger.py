"""
Stage 05 — Debugger Agent.

Specialized repair worker that receives generated React code along with
validation errors from Stage 04 and applies targeted fixes using an LLM.
Falls back to pattern-based fixes when LLM is unavailable.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Optional

from memory.schemas import CodeGenResult, GeneratedFile, ValidationError, ValidationResult

logger = logging.getLogger(__name__)

# Try to import Google Generative AI
try:
    import google.generativeai as genai

    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False
    logger.info("google-generativeai not installed — LLM debug repair unavailable.")


class DebuggerAgent:
    """
    Repair worker agent that resolves syntax errors or lint failures
    caught during Stage 04 (Code Validator).

    Strategies:
    1. LLM-based repair (Gemini) — sends errors + code, gets fixed code back
    2. Pattern-based fallback — common TypeScript/React fixes
    """

    def __init__(self) -> None:
        self.name = "DebuggerAgent"
        self._model = None
        if GENAI_AVAILABLE:
            api_key = os.getenv("GEMINI_API_KEY", "")
            if api_key and api_key != "your_gemini_api_key_here":
                try:
                    genai.configure(api_key=api_key)
                    self._model = genai.GenerativeModel("gemini-2.0-flash")
                    logger.info("[DebuggerAgent] Gemini LLM repair enabled.")
                except Exception as exc:
                    logger.warning("[DebuggerAgent] Gemini init failed: %s", exc)

    async def repair(
        self,
        result: CodeGenResult,
        validation: ValidationResult,
    ) -> CodeGenResult:
        """
        Attempt to fix validation errors in the generated code.

        Args:
            result: Current CodeGenResult with potentially broken files.
            validation: ValidationResult containing the errors to fix.

        Returns:
            A new CodeGenResult with repaired files.
        """
        if validation.passed or not validation.errors:
            logger.info("[%s] No errors to fix.", self.name)
            return result

        logger.info(
            "[%s] Attempting to repair %d errors (iteration %d)",
            self.name,
            len(validation.errors),
            validation.loop_iteration,
        )

        # Group errors by file
        errors_by_file: dict[str, list[ValidationError]] = {}
        for err in validation.errors:
            # Normalize file path to component name
            file_key = err.file.split("/")[-1] if "/" in err.file else err.file
            errors_by_file.setdefault(file_key, []).append(err)

        # Apply fixes to each affected file
        repaired_files: list[GeneratedFile] = []
        for gen_file in result.files:
            file_errors = errors_by_file.get(gen_file.file_name, [])
            if file_errors:
                fixed_content = await self._fix_file(gen_file, file_errors)
                repaired_files.append(
                    GeneratedFile(
                        file_name=gen_file.file_name,
                        file_path=gen_file.file_path,
                        content=fixed_content,
                        component_id=gen_file.component_id,
                        screenshot_path=gen_file.screenshot_path,
                    )
                )
            else:
                repaired_files.append(gen_file)

        return CodeGenResult(
            files=repaired_files,
            index_file=result.index_file,
            screenshots=result.screenshots,
        )

    async def _fix_file(
        self,
        gen_file: GeneratedFile,
        errors: list[ValidationError],
    ) -> str:
        """Fix a single file's errors."""

        # Try LLM-based repair first
        if self._model:
            try:
                return await self._llm_repair(gen_file, errors)
            except Exception as exc:
                logger.warning(
                    "[%s] LLM repair failed for %s, falling back to patterns: %s",
                    self.name,
                    gen_file.file_name,
                    exc,
                )

        # Fall back to pattern-based fixes
        return self._pattern_repair(gen_file.content, errors)

    async def _llm_repair(
        self,
        gen_file: GeneratedFile,
        errors: list[ValidationError],
    ) -> str:
        """Use Gemini to repair TypeScript errors in a React component file."""
        import asyncio

        error_list = "\n".join(
            f"  - Line {e.line}: [{e.code}] {e.message}" for e in errors
        )

        prompt = f"""You are a TypeScript/React expert debugger. Fix ALL the following TypeScript compilation errors in this React component file.

## File: {gen_file.file_name}

## Errors:
{error_list}

## Current Code:
```tsx
{gen_file.content}
```

## Instructions:
- Fix ALL listed errors
- Return ONLY the corrected TypeScript code, no markdown fences, no explanation
- Preserve the original structure, styling, and functionality
- Ensure all imports are correct
- Ensure all types are valid
"""

        response = await asyncio.to_thread(
            self._model.generate_content, prompt
        )

        fixed = response.text.strip()
        # Strip markdown code fences if the model included them
        if fixed.startswith("```"):
            lines = fixed.split("\n")
            # Remove first and last fence lines
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            fixed = "\n".join(lines)

        return fixed

    def _pattern_repair(self, content: str, errors: list[ValidationError]) -> str:
        """Apply common TypeScript/React pattern-based fixes."""
        fixed = content

        for err in errors:
            # Fix missing React import
            if "Cannot find name 'React'" in err.message:
                if "import React" not in fixed:
                    fixed = "import React from 'react';\n" + fixed

            # Fix `import { React }` → `import React`
            if "has no exported member 'React'" in err.message:
                fixed = fixed.replace(
                    "import { React } from 'react';",
                    "import React from 'react';",
                )
                fixed = re.sub(
                    r"import \{ React, (.+?) \} from 'react';",
                    r"import React, { \1 } from 'react';",
                    fixed,
                )

            # Fix missing useState import
            if "Cannot find name 'useState'" in err.message:
                if "useState" not in fixed.split("\n")[0]:
                    fixed = fixed.replace(
                        "import React from 'react';",
                        "import React, { useState } from 'react';",
                    )

            # Fix JSX element type errors — add React.FC type
            if "JSX element" in err.message and "does not have any construct" in err.message:
                # Usually means a component isn't typed correctly
                pass

            # Fix missing semicolons
            if "';' expected" in err.message and err.line > 0:
                lines = fixed.split("\n")
                if err.line - 1 < len(lines):
                    line = lines[err.line - 1]
                    if not line.rstrip().endswith(";") and not line.rstrip().endswith("{") and not line.rstrip().endswith("}"):
                        lines[err.line - 1] = line.rstrip() + ";"
                    fixed = "\n".join(lines)

        return fixed
