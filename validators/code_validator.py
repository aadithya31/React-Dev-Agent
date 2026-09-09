"""
Stage 04 — Code Validator.

Scaffolds the generated React project into a temp directory and runs
TypeScript type-checking via `npx tsc --noEmit` to catch syntax errors,
missing props, or invalid types.

Supports up to 3 automatic retry loops when paired with the Debugger (Stage 05).
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from langfuse import observe

from memory.schemas import CodeGenResult, ValidationError, ValidationResult

logger = logging.getLogger(__name__)


class CodeValidator:
    """
    TypeScript validation engine for generated React components.

    Scaffolds a temporary Vite project with the generated code and runs
    `npx tsc --noEmit` to validate type correctness.
    """

    MAX_ITERATIONS = 3

    def __init__(self, output_dir: str = "./output") -> None:
        self.output_dir = Path(output_dir)

    @observe(as_type="span")
    async def validate(
        self,
        result: CodeGenResult,
        iteration: int = 0,
    ) -> ValidationResult:
        """
        Validate the generated code by running TypeScript type-checking.

        Args:
            result: CodeGenResult with generated component files.
            iteration: Current loop iteration (0-based).

        Returns:
            ValidationResult with pass/fail status and any errors found.
        """
        if not result.files:
            logger.warning("[CodeValidator] No files to validate.")
            return ValidationResult(
                passed=True,
                loop_iteration=iteration,
                max_iterations=self.MAX_ITERATIONS,
            )

        logger.info(
            "[CodeValidator] Starting validation (iteration %d/%d) for %d files",
            iteration + 1,
            self.MAX_ITERATIONS,
            len(result.files),
        )

        # Scaffold temp project
        tmp_dir = Path(tempfile.mkdtemp(prefix="code_validate_"))

        try:
            from project_scaffolder import ProjectScaffolder

            scaffolder = ProjectScaffolder(output_dir=str(self.output_dir))
            scaffolder.scaffold_to_dir(result, tmp_dir)

            # Install dependencies
            install_proc = await asyncio.to_thread(
                self._run_subprocess,
                ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund"],
                tmp_dir,
                timeout=120,
            )
            if install_proc["returncode"] != 0:
                logger.error("[CodeValidator] npm install failed: %s", install_proc["stderr"][:500])
                return ValidationResult(
                    passed=False,
                    errors=[
                        ValidationError(
                            file="package.json",
                            message=f"npm install failed: {install_proc['stderr'][:200]}",
                        )
                    ],
                    loop_iteration=iteration,
                    max_iterations=self.MAX_ITERATIONS,
                    error_count=1,
                )

            # Run TypeScript type-checking
            tsc_proc = await asyncio.to_thread(
                self._run_subprocess,
                ["npx", "tsc", "--noEmit", "--pretty", "false"],
                tmp_dir,
                timeout=60,
            )

            if tsc_proc["returncode"] == 0:
                logger.info("[CodeValidator] ✓ All type checks passed (iteration %d)", iteration + 1)
                return ValidationResult(
                    passed=True,
                    loop_iteration=iteration,
                    max_iterations=self.MAX_ITERATIONS,
                )

            # Parse TypeScript errors
            errors = self._parse_tsc_errors(tsc_proc["stdout"] + tsc_proc["stderr"])

            logger.info(
                "[CodeValidator] ✗ Found %d errors (iteration %d/%d)",
                len(errors),
                iteration + 1,
                self.MAX_ITERATIONS,
            )

            return ValidationResult(
                passed=False,
                errors=errors,
                loop_iteration=iteration,
                max_iterations=self.MAX_ITERATIONS,
                error_count=len(errors),
            )

        except Exception as exc:
            logger.exception("[CodeValidator] Validation failed: %s", exc)
            return ValidationResult(
                passed=False,
                errors=[
                    ValidationError(
                        file="<system>",
                        message=f"Validation system error: {exc}",
                    )
                ],
                loop_iteration=iteration,
                max_iterations=self.MAX_ITERATIONS,
                error_count=1,
            )

        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _run_subprocess(
        self, cmd: list[str], cwd: Path, timeout: int = 60
    ) -> dict:
        """Run a subprocess synchronously (called via asyncio.to_thread)."""
        import subprocess

        try:
            proc = subprocess.run(
                cmd,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return {
                "returncode": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
        except subprocess.TimeoutExpired:
            return {
                "returncode": -1,
                "stdout": "",
                "stderr": f"Command timed out after {timeout}s",
            }

    def _parse_tsc_errors(self, output: str) -> list[ValidationError]:
        """Parse TypeScript compiler error output into ValidationError objects."""
        errors: list[ValidationError] = []

        # Match patterns like: src/components/App.tsx(3,10): error TS2304: Cannot find name 'foo'.
        pattern = re.compile(
            r"(.+?)\((\d+),(\d+)\):\s*error\s+(TS\d+):\s*(.+)"
        )

        for line in output.split("\n"):
            line = line.strip()
            if not line:
                continue

            match = pattern.match(line)
            if match:
                errors.append(
                    ValidationError(
                        file=match.group(1),
                        line=int(match.group(2)),
                        column=int(match.group(3)),
                        code=match.group(4),
                        message=match.group(5),
                    )
                )
            elif "error TS" in line:
                # Fallback for errors without position info
                errors.append(
                    ValidationError(
                        file="<unknown>",
                        message=line,
                    )
                )

        return errors
