"""
Stage 07 — LLM Eval (LangSmith).

Runs automated LLM-as-a-judge evaluations assessing semantic fidelity,
code cleanliness, and requirement alignment. Integrates with the LangSmith
SDK for experiment tracing when available, with a standalone Gemini-based
fallback for evaluation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any, Optional

from memory.schemas import CodeGenResult, LangSmithEvalResult

logger = logging.getLogger(__name__)

# Try to import LangSmith SDK
try:
    from langsmith import Client as LangSmithClient

    LANGSMITH_AVAILABLE = True
except ImportError:
    LANGSMITH_AVAILABLE = False
    logger.info("langsmith SDK not installed — LangSmith tracing disabled.")

# Try to import Gemini for standalone LLM-as-a-judge
try:
    import google.generativeai as genai

    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False


class LangSmithEvaluator:
    """
    LLM-as-a-judge evaluator for migration quality assessment.

    Evaluates generated React code on three dimensions:
    1. Semantic Fidelity — does the output preserve the original HTML's meaning?
    2. Code Cleanliness — is the code well-structured, idiomatic React/TS?
    3. Requirement Alignment — does it follow React + Tailwind CSS best practices?

    Integrates with LangSmith for tracing and experiment logging when available.
    Falls back to standalone Gemini evaluation otherwise.
    """

    def __init__(self) -> None:
        self.name = "LangSmithEvaluator"
        self._langsmith_client: Optional[Any] = None
        self._genai_model: Optional[Any] = None

        # Initialize LangSmith client if available
        if LANGSMITH_AVAILABLE:
            api_key = os.getenv("LANGSMITH_API_KEY", "")
            if api_key and api_key != "your_langsmith_api_key_here":
                try:
                    self._langsmith_client = LangSmithClient(api_key=api_key)
                    logger.info("[%s] LangSmith tracing enabled.", self.name)
                except Exception as exc:
                    logger.warning("[%s] LangSmith init failed: %s", self.name, exc)

        # Initialize Gemini for evaluation
        if GENAI_AVAILABLE:
            api_key = os.getenv("GEMINI_API_KEY", "")
            if api_key and api_key != "your_gemini_api_key_here":
                try:
                    genai.configure(api_key=api_key)
                    self._genai_model = genai.GenerativeModel("gemini-2.0-flash")
                    logger.info("[%s] Gemini evaluator enabled.", self.name)
                except Exception as exc:
                    logger.warning("[%s] Gemini init failed: %s", self.name, exc)

    async def evaluate(
        self,
        result: CodeGenResult,
        original_html: str,
        original_md: str = "",
        fidelity_score: int = 0,
    ) -> LangSmithEvalResult:
        """
        Run LLM-as-a-judge evaluation on the generated code.

        Args:
            result: CodeGenResult with generated component files.
            original_html: Original HTML that was migrated.
            original_md: Original Markdown context.
            fidelity_score: Playwright fidelity score from Stage 06.

        Returns:
            LangSmithEvalResult with evaluation scores and summary.
        """
        if not self._genai_model:
            logger.warning("[%s] No LLM available for evaluation.", self.name)
            return LangSmithEvalResult(
                summary="Evaluation skipped — no LLM API key configured.",
                overall=0.0,
            )

        logger.info("[%s] Running LLM-as-a-judge evaluation...", self.name)

        # Build the evaluation prompt
        code_listing = self._build_code_listing(result)
        prompt = self._build_eval_prompt(
            original_html, original_md, code_listing, fidelity_score
        )

        try:
            # Run evaluation
            response = await asyncio.to_thread(
                self._genai_model.generate_content, prompt
            )

            eval_result = self._parse_eval_response(response.text)

            # Log to LangSmith if available
            run_url = None
            if self._langsmith_client:
                try:
                    run_url = await self._log_to_langsmith(
                        original_html, code_listing, eval_result
                    )
                    eval_result.run_url = run_url
                except Exception as exc:
                    logger.warning("[%s] LangSmith logging failed: %s", self.name, exc)

            logger.info(
                "[%s] Evaluation complete — Overall: %.1f/100",
                self.name,
                eval_result.overall,
            )
            return eval_result

        except Exception as exc:
            logger.exception("[%s] Evaluation failed: %s", self.name, exc)
            return LangSmithEvalResult(
                summary=f"Evaluation failed: {exc}",
                overall=0.0,
            )

    def _build_code_listing(self, result: CodeGenResult) -> str:
        """Build a combined code listing from all generated files."""
        parts = []
        for f in result.files:
            parts.append(f"// ═══ {f.file_path} ═══")
            parts.append(f.content)
            parts.append("")
        return "\n".join(parts)

    def _build_eval_prompt(
        self,
        original_html: str,
        original_md: str,
        code_listing: str,
        fidelity_score: int,
    ) -> str:
        """Build the LLM-as-a-judge evaluation prompt."""
        return f"""You are an expert code reviewer and UI migration evaluator. Evaluate the quality of a React migration from legacy HTML.

## Original HTML (truncated to 2000 chars):
```html
{original_html[:2000]}
```

{f'''## Original Markdown Context (truncated):
```markdown
{original_md[:1000]}
```''' if original_md else ''}

## Generated React + Tailwind CSS Components:
```tsx
{code_listing[:4000]}
```

## Playwright Visual Fidelity Score: {fidelity_score}/100

## Evaluation Criteria

Score each dimension from 0.0 to 100.0:

1. **Semantic Fidelity** (semantic_fidelity): Does the React output preserve the meaning, structure, and hierarchy of the original HTML? Are all significant elements represented?

2. **Code Cleanliness** (code_cleanliness): Is the generated code well-structured, idiomatic React with TypeScript? Are components properly modularized? Are props and state correctly typed?

3. **Requirement Alignment** (requirement_alignment): Does the code follow React + Tailwind CSS utility-first best practices? Are components functional components? Are Tailwind classes used appropriately?

## Response Format

Respond with ONLY a valid JSON object (no markdown fences):
{{
  "semantic_fidelity": <number 0-100>,
  "code_cleanliness": <number 0-100>,
  "requirement_alignment": <number 0-100>,
  "overall": <number 0-100>,
  "summary": "<2-3 sentence evaluation narrative>"
}}
"""

    def _parse_eval_response(self, response_text: str) -> LangSmithEvalResult:
        """Parse the LLM evaluation response into a structured result."""
        text = response_text.strip()

        # Strip markdown code fences if present
        if text.startswith("```"):
            lines = text.split("\n")
            lines = [l for l in lines if not l.strip().startswith("```")]
            text = "\n".join(lines)

        try:
            data = json.loads(text)
            return LangSmithEvalResult(
                semantic_fidelity=float(data.get("semantic_fidelity", 0)),
                code_cleanliness=float(data.get("code_cleanliness", 0)),
                requirement_alignment=float(data.get("requirement_alignment", 0)),
                overall=float(data.get("overall", 0)),
                summary=str(data.get("summary", "")),
            )
        except (json.JSONDecodeError, ValueError) as exc:
            logger.warning("[%s] Failed to parse eval response: %s", self.name, exc)
            # Try to extract scores with regex
            scores: dict[str, float] = {}
            for key in ["semantic_fidelity", "code_cleanliness", "requirement_alignment", "overall"]:
                match = re.search(rf'"{key}":\s*(\d+\.?\d*)', text)
                if match:
                    scores[key] = float(match.group(1))

            return LangSmithEvalResult(
                semantic_fidelity=scores.get("semantic_fidelity", 0.0),
                code_cleanliness=scores.get("code_cleanliness", 0.0),
                requirement_alignment=scores.get("requirement_alignment", 0.0),
                overall=scores.get("overall", 0.0),
                summary=text[:200] if not scores else "Parsed from partial response.",
            )

    async def _log_to_langsmith(
        self,
        original_html: str,
        code_listing: str,
        eval_result: LangSmithEvalResult,
    ) -> Optional[str]:
        """Log evaluation results to LangSmith as a traced run."""
        project_name = os.getenv("LANGSMITH_PROJECT", "react-dev-agent")

        run = await asyncio.to_thread(
            self._langsmith_client.create_run,
            name="migration_evaluation",
            run_type="evaluation",
            project_name=project_name,
            inputs={"original_html_length": len(original_html)},
            outputs={
                "semantic_fidelity": eval_result.semantic_fidelity,
                "code_cleanliness": eval_result.code_cleanliness,
                "requirement_alignment": eval_result.requirement_alignment,
                "overall": eval_result.overall,
                "summary": eval_result.summary,
            },
        )

        logger.info("[%s] Logged evaluation to LangSmith project: %s", self.name, project_name)
        return None  # LangSmith client may not return URL directly
