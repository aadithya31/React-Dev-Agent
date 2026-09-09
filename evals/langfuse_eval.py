"""
Stage 07 — LLM Eval (Langfuse).

Runs automated LLM-as-a-judge evaluations assessing semantic fidelity,
code cleanliness, and requirement alignment. Integrates with the Langfuse
SDK for experiment tracing and score tracking when available.

Primary evaluator: DeepSeek V4 Pro via NVIDIA NIM (build.nvidia.com)
  Client   : langchain_nvidia_ai_endpoints.ChatNVIDIA
  Model ID : deepseek-ai/deepseek-v4-pro-0813
  Env var  : NVIDIA_API_KEY

Fallback evaluator: Google Gemini (gemini-2.0-flash)
  Env var  : GEMINI_API_KEY
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any, Optional

from memory.schemas import CodeGenResult, LangfuseEvalResult

logger = logging.getLogger(__name__)

# Try to import Langfuse SDK
try:
    from langfuse import Langfuse

    LANGFUSE_AVAILABLE = True
except ImportError:
    LANGFUSE_AVAILABLE = False
    logger.info("langfuse SDK not installed — Langfuse tracing disabled.")

# Try to import ChatNVIDIA (used to call DeepSeek V4 Pro via NVIDIA NIM)
try:
    from langchain_nvidia_ai_endpoints import ChatNVIDIA

    NVIDIA_LC_AVAILABLE = True
except ImportError:
    NVIDIA_LC_AVAILABLE = False
    logger.info("langchain-nvidia-ai-endpoints not installed — DeepSeek V4 Pro evaluator disabled.")

# Try to import Gemini for fallback LLM-as-a-judge
try:
    import google.generativeai as genai

    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False

# NVIDIA NIM defaults (all overridable via env vars)
_NVIDIA_MODEL_DEFAULT = "deepseek-ai/deepseek-v4-pro-0813"
_NVIDIA_TEMPERATURE_DEFAULT = "1"
_NVIDIA_TOP_P_DEFAULT = "0.95"
_NVIDIA_MAX_TOKENS_DEFAULT = "16384"
_NVIDIA_SEED_DEFAULT = "42"
_NVIDIA_THINKING_DEFAULT = "false"


class LangfuseEvaluator:
    """
    LLM-as-a-judge evaluator for migration quality assessment integrated with Langfuse.

    Evaluates generated React code on three dimensions:
    1. Semantic Fidelity — does the output preserve the original HTML's meaning?
    2. Code Cleanliness — is the code well-structured, idiomatic React/TS?
    3. Requirement Alignment — does it follow React + Tailwind CSS best practices?

    Primary model  : NVIDIA NIM  (NVIDIA_API_KEY required)
    Fallback model : Google Gemini 2.0 Flash  (GEMINI_API_KEY required)
    Telemetry      : Langfuse (optional)

    Env vars for NVIDIA NIM evaluator:
        NVIDIA_API_KEY          — API key (required)
        NVIDIA_MODEL            — Model ID (default: deepseek-ai/deepseek-v4-pro-0813)
        NVIDIA_TEMPERATURE      — Sampling temperature (default: 1)
        NVIDIA_TOP_P            — Top-p / nucleus sampling (default: 0.95)
        NVIDIA_MAX_TOKENS       — Max output tokens (default: 16384)
        NVIDIA_SEED             — Random seed (default: 42)
        NVIDIA_THINKING         — Enable thinking/reasoning (default: false)
    """

    def __init__(self, llm_provider: str = "gemini") -> None:
        self.name = "LangfuseEvaluator"
        self._langfuse_client: Optional[Any] = None
        self._kimi_client: Optional["ChatNVIDIA"] = None  # langchain_nvidia_ai_endpoints
        self._genai_model: Optional[Any] = None            # Gemini fallback
        self._provider = llm_provider.lower()

        # ── Langfuse telemetry ────────────────────────────────────────────
        if LANGFUSE_AVAILABLE:
            pub_key = os.getenv("LANGFUSE_PUBLIC_KEY", "")
            sec_key = os.getenv("LANGFUSE_SECRET_KEY", "")
            host = os.getenv("LANGFUSE_HOST", "https://us.cloud.langfuse.com")

            if pub_key and pub_key != "your_langfuse_public_key_here" and sec_key and sec_key != "your_langfuse_secret_key_here":
                try:
                    self._langfuse_client = Langfuse(
                        public_key=pub_key,
                        secret_key=sec_key,
                        host=host,
                    )
                    logger.info("[%s] Langfuse telemetry enabled (host=%s).", self.name, host)
                except Exception as exc:
                    logger.warning("[%s] Langfuse init failed: %s", self.name, exc)

        # ── Primary: NVIDIA NIM evaluator (ChatNVIDIA) — only when provider is nvidia ──
        if self._provider == "nvidia" and NVIDIA_LC_AVAILABLE:
            nvidia_key = os.getenv("NVIDIA_API_KEY", "")
            if nvidia_key and nvidia_key != "your_nvidia_api_key_here":
                nvidia_model = os.getenv("NVIDIA_MODEL", _NVIDIA_MODEL_DEFAULT)
                nvidia_temperature = float(os.getenv("NVIDIA_TEMPERATURE", _NVIDIA_TEMPERATURE_DEFAULT))
                nvidia_top_p = float(os.getenv("NVIDIA_TOP_P", _NVIDIA_TOP_P_DEFAULT))
                nvidia_max_tokens = int(os.getenv("NVIDIA_MAX_TOKENS", _NVIDIA_MAX_TOKENS_DEFAULT))
                nvidia_seed = int(os.getenv("NVIDIA_SEED", _NVIDIA_SEED_DEFAULT))
                nvidia_thinking = os.getenv("NVIDIA_THINKING", _NVIDIA_THINKING_DEFAULT).lower() in ("true", "1", "yes")

                try:
                    self._kimi_client = ChatNVIDIA(
                        model=nvidia_model,
                        api_key=nvidia_key,
                        temperature=nvidia_temperature,
                        top_p=nvidia_top_p,
                        max_tokens=nvidia_max_tokens,
                        seed=nvidia_seed,
                        chat_template_kwargs={"thinking": nvidia_thinking},
                    )
                    logger.info(
                        "[%s] NVIDIA NIM evaluator enabled (model=%s, temp=%.1f, top_p=%.2f, "
                        "max_tokens=%d, seed=%d, thinking=%s).",
                        self.name, nvidia_model, nvidia_temperature, nvidia_top_p,
                        nvidia_max_tokens, nvidia_seed, nvidia_thinking,
                    )
                except Exception as exc:
                    logger.warning("[%s] NVIDIA NIM / ChatNVIDIA init failed: %s", self.name, exc)
            else:
                logger.info("[%s] NVIDIA_API_KEY not set — NVIDIA NIM evaluator disabled.", self.name)

        # ── Gemini evaluator — always for gemini provider, fallback for nvidia ──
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
        session_id: str = "",
    ) -> LangfuseEvalResult:
        """
        Run LLM-as-a-judge evaluation on the generated code and log trace to Langfuse.

        Args:
            result: CodeGenResult with generated component files.
            original_html: Original HTML that was migrated.
            original_md: Original Markdown context.
            fidelity_score: Playwright fidelity score from Stage 06.
            session_id: Optional session identifier.

        Returns:
            LangfuseEvalResult with evaluation scores and trace URL.
        """
        if not self._kimi_client and not self._genai_model:
            logger.warning("[%s] No LLM available for evaluation (set NVIDIA_API_KEY or GEMINI_API_KEY).", self.name)
            return LangfuseEvalResult(
                summary="Evaluation skipped — no LLM API key configured.",
                overall=0.0,
            )

        # Pick the active evaluator (NVIDIA NIM preferred)
        use_kimi = self._kimi_client is not None
        nvidia_model = os.getenv("NVIDIA_MODEL", _NVIDIA_MODEL_DEFAULT)
        logger.info(
            "[%s] Running LLM-as-a-judge evaluation with %s...",
            self.name,
            f"{nvidia_model} via NVIDIA NIM" if use_kimi else "Gemini 2.0 Flash",
        )

        # Build the evaluation prompt
        code_listing = self._build_code_listing(result)
        prompt = self._build_eval_prompt(
            original_html, original_md, code_listing, fidelity_score
        )

        try:
            # ── Call the active LLM ───────────────────────────────────────
            if use_kimi:
                # NVIDIA NIM via ChatNVIDIA — streaming, captures reasoning_content
                lc_messages = [
                    {
                        "role": "system",
                        "content": (
                            "You are an expert code reviewer and UI migration evaluator. "
                            "Respond ONLY with the requested JSON — no markdown fences, no commentary."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ]
                reasoning_parts: list[str] = []
                content_parts: list[str] = []

                def _stream_kimi() -> None:
                    for chunk in self._kimi_client.stream(lc_messages):
                        if (
                            chunk.additional_kwargs
                            and "reasoning_content" in chunk.additional_kwargs
                        ):
                            reasoning_parts.append(
                                chunk.additional_kwargs["reasoning_content"]
                            )
                        if chunk.content:
                            content_parts.append(chunk.content)

                await asyncio.to_thread(_stream_kimi)

                response_text = "".join(content_parts)
                if reasoning_parts:
                    logger.debug(
                        "[%s] NVIDIA NIM reasoning tokens: %d chars",
                        self.name,
                        sum(len(r) for r in reasoning_parts),
                    )
            else:
                # Gemini fallback (sync, wrapped in thread)
                response = await asyncio.to_thread(
                    self._genai_model.generate_content, prompt
                )
                response_text = response.text

            eval_result = self._parse_eval_response(response_text)

            # Log to Langfuse if available
            if self._langfuse_client:
                try:
                    trace_id, trace_url = await self._log_to_langfuse(
                        original_html, code_listing, eval_result, session_id
                    )
                    eval_result.trace_id = trace_id
                    eval_result.trace_url = trace_url
                except Exception as exc:
                    logger.warning("[%s] Langfuse logging failed: %s", self.name, exc)

            logger.info(
                "[%s] Evaluation complete — Overall: %.1f/100",
                self.name,
                eval_result.overall,
            )
            return eval_result

        except Exception as exc:
            logger.exception("[%s] Evaluation failed: %s", self.name, exc)
            return LangfuseEvalResult(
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

    def _parse_eval_response(self, response_text: str) -> LangfuseEvalResult:
        """Parse the LLM evaluation response into a structured result."""
        text = response_text.strip()

        # Strip markdown code fences if present
        if text.startswith("```"):
            lines = text.split("\n")
            lines = [l for l in lines if not l.strip().startswith("```")]
            text = "\n".join(lines)

        try:
            data = json.loads(text)
            return LangfuseEvalResult(
                semantic_fidelity=float(data.get("semantic_fidelity", 0)),
                code_cleanliness=float(data.get("code_cleanliness", 0)),
                requirement_alignment=float(data.get("requirement_alignment", 0)),
                overall=float(data.get("overall", 0)),
                summary=str(data.get("summary", "")),
            )
        except (json.JSONDecodeError, ValueError) as exc:
            logger.warning("[%s] Failed to parse eval response: %s", self.name, exc)
            scores: dict[str, float] = {}
            for key in ["semantic_fidelity", "code_cleanliness", "requirement_alignment", "overall"]:
                match = re.search(rf'"{key}":\s*(\d+\.?\d*)', text)
                if match:
                    scores[key] = float(match.group(1))

            return LangfuseEvalResult(
                semantic_fidelity=scores.get("semantic_fidelity", 0.0),
                code_cleanliness=scores.get("code_cleanliness", 0.0),
                requirement_alignment=scores.get("requirement_alignment", 0.0),
                overall=scores.get("overall", 0.0),
                summary=text[:200] if not scores else "Parsed from partial response.",
            )

    async def _log_to_langfuse(
        self,
        original_html: str,
        code_listing: str,
        eval_result: LangfuseEvalResult,
        session_id: str = "",
    ) -> tuple[Optional[str], Optional[str]]:
        """Log evaluation results to Langfuse as a trace with evaluation scores."""
        trace = await asyncio.to_thread(
            self._langfuse_client.trace,
            name="react_migration_eval",
            session_id=session_id or None,
            input={"original_html_length": len(original_html)},
            output={
                "overall_score": eval_result.overall,
                "summary": eval_result.summary,
            },
            metadata={
                "semantic_fidelity": eval_result.semantic_fidelity,
                "code_cleanliness": eval_result.code_cleanliness,
                "requirement_alignment": eval_result.requirement_alignment,
            },
        )

        # Log individual evaluation metrics to Langfuse
        await asyncio.to_thread(
            trace.score,
            name="semantic_fidelity",
            value=eval_result.semantic_fidelity / 100.0,
            comment="HTML to React structural preservation score",
        )

        await asyncio.to_thread(
            trace.score,
            name="code_cleanliness",
            value=eval_result.code_cleanliness / 100.0,
            comment="TypeScript & modularization score",
        )

        await asyncio.to_thread(
            trace.score,
            name="requirement_alignment",
            value=eval_result.requirement_alignment / 100.0,
            comment="Tailwind CSS & React best practices score",
        )

        await asyncio.to_thread(
            trace.score,
            name="overall_quality",
            value=eval_result.overall / 100.0,
            comment=eval_result.summary,
        )

        await asyncio.to_thread(self._langfuse_client.flush)

        trace_id = getattr(trace, "id", None)
        host = os.getenv("LANGFUSE_HOST", "https://us.cloud.langfuse.com").rstrip("/")
        trace_url = f"{host}/trace/{trace_id}" if trace_id else None

        logger.info(
            "[%s] Logged trace to Langfuse (trace_id=%s, url=%s)",
            self.name,
            trace_id,
            trace_url,
        )
        return trace_id, trace_url
