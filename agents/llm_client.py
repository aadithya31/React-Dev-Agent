"""
Unified LLM Client with fallback chain.

Provides a single async interface for LLM calls used by CodeGenAgent and
DebuggerAgent. Supports multiple backends with automatic fallback:

  Primary  : NVIDIA NIM / DeepSeek V4 Pro  (NVIDIA_API_KEY)
  Fallback : Google Gemini 2.0 Flash       (GEMINI_API_KEY)
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Optional

from langfuse import observe, get_client

logger = logging.getLogger(__name__)

# Try to import NVIDIA ChatNVIDIA
try:
    from langchain_nvidia_ai_endpoints import ChatNVIDIA

    NVIDIA_LC_AVAILABLE = True
except ImportError:
    NVIDIA_LC_AVAILABLE = False

# Try to import Google Generative AI
try:
    import google.generativeai as genai

    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False


# ── Default NVIDIA NIM settings ────────────────────────────────────────────

_NVIDIA_MODEL_DEFAULT = "deepseek-ai/deepseek-v4-pro-0813"
_NVIDIA_TEMPERATURE_DEFAULT = "0.7"
_NVIDIA_TOP_P_DEFAULT = "0.95"
_NVIDIA_MAX_TOKENS_DEFAULT = "16384"


class LLMClient:
    """
    Unified LLM client with user-selectable provider.

    Usage:
        client = LLMClient(provider="gemini")   # Use Gemini exclusively
        client = LLMClient(provider="nvidia")   # Use NVIDIA primary, Gemini fallback
        code = await client.generate(prompt, system_prompt="You are a React expert.")
    """

    def __init__(self, provider: str = "gemini") -> None:
        self.name = "LLMClient"
        self._nvidia_client: Optional[ChatNVIDIA] = None
        self._genai_model = None
        self._active_backend: str = "none"
        self._provider = provider.lower()

        if self._provider == "nvidia":
            # ── Primary: NVIDIA NIM ──────────────────────────────────────
            self._init_nvidia()
            # ── Fallback: Google Gemini ──────────────────────────────────
            self._init_gemini()
        else:
            # ── Gemini only (default) ───────────────────────────────────
            self._init_gemini()

        if self._active_backend == "none":
            logger.warning(
                "[%s] No LLM backend available for provider=%s. Set NVIDIA_API_KEY or GEMINI_API_KEY.",
                self.name, self._provider,
            )

    def _init_nvidia(self) -> None:
        """Initialize the NVIDIA NIM backend."""
        if not NVIDIA_LC_AVAILABLE:
            return
        nvidia_key = os.getenv("NVIDIA_API_KEY", "")
        if not nvidia_key or nvidia_key == "your_nvidia_api_key_here":
            return
        nvidia_model = os.getenv("NVIDIA_MODEL", _NVIDIA_MODEL_DEFAULT)
        nvidia_temperature = float(os.getenv("NVIDIA_TEMPERATURE", _NVIDIA_TEMPERATURE_DEFAULT))
        nvidia_top_p = float(os.getenv("NVIDIA_TOP_P", _NVIDIA_TOP_P_DEFAULT))
        nvidia_max_tokens = int(os.getenv("NVIDIA_MAX_TOKENS", _NVIDIA_MAX_TOKENS_DEFAULT))
        try:
            self._nvidia_client = ChatNVIDIA(
                model=nvidia_model,
                api_key=nvidia_key,
                temperature=nvidia_temperature,
                top_p=nvidia_top_p,
                max_tokens=nvidia_max_tokens,
            )
            self._active_backend = "nvidia"
            logger.info(
                "[%s] NVIDIA NIM backend enabled (model=%s).",
                self.name, nvidia_model,
            )
        except Exception as exc:
            logger.warning("[%s] NVIDIA NIM init failed: %s", self.name, exc)

    def _init_gemini(self) -> None:
        """Initialize the Google Gemini backend."""
        if not GENAI_AVAILABLE:
            return
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key or api_key == "your_gemini_api_key_here":
            return
        try:
            genai.configure(api_key=api_key)
            self._genai_model = genai.GenerativeModel("gemini-2.0-flash")
            if self._active_backend == "none":
                self._active_backend = "gemini"
            logger.info("[%s] Gemini backend enabled.", self.name)
        except Exception as exc:
            logger.warning("[%s] Gemini init failed: %s", self.name, exc)

    @property
    def is_available(self) -> bool:
        """Whether at least one LLM backend is configured."""
        return self._nvidia_client is not None or self._genai_model is not None

    @property
    def backend_name(self) -> str:
        """Name of the currently active backend."""
        return self._active_backend

    @observe(as_type="generation")
    async def generate(
        self,
        prompt: str,
        system_prompt: str = "",
    ) -> str:
        """
        Generate a response from the LLM.

        Uses the provider selected at init time. For NVIDIA provider,
        tries NVIDIA NIM first and falls back to Gemini on failure.
        For Gemini provider, uses Gemini exclusively.

        Args:
            prompt: The user prompt.
            system_prompt: Optional system prompt for context.

        Returns:
            The cleaned LLM response text.

        Raises:
            RuntimeError: If no LLM backend is available or all backends fail.
        """
        if not self.is_available:
            raise RuntimeError("No LLM backend available. Set NVIDIA_API_KEY or GEMINI_API_KEY.")

        model_name = "unknown"
        if self._active_backend == "nvidia" and self._nvidia_client is not None:
            model_name = getattr(self._nvidia_client, "model", "deepseek-ai/deepseek-v4-pro-0813")
        elif self._active_backend == "gemini" and self._genai_model is not None:
            model_name = getattr(self._genai_model, "model_name", "gemini-2.0-flash")

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        get_client().update_current_generation(
            name="LLMClient.generate",
            model=model_name,
            input=messages,
        )

        if self._provider == "nvidia":
            # Try NVIDIA NIM first, fall back to Gemini
            if self._nvidia_client is not None:
                try:
                    res = await self._generate_nvidia(prompt, system_prompt)
                    get_client().update_current_generation(output=res)
                    return res
                except Exception as exc:
                    logger.warning(
                        "[%s] NVIDIA NIM generation failed, trying Gemini fallback: %s",
                        self.name, exc,
                    )
            if self._genai_model is not None:
                try:
                    res = await self._generate_gemini(prompt, system_prompt)
                    get_client().update_current_generation(output=res)
                    return res
                except Exception as exc:
                    logger.error("[%s] Gemini fallback also failed: %s", self.name, exc)
                    raise RuntimeError(f"All LLM backends failed. Last error: {exc}") from exc
        else:
            # Gemini only
            if self._genai_model is not None:
                try:
                    res = await self._generate_gemini(prompt, system_prompt)
                    get_client().update_current_generation(output=res)
                    return res
                except Exception as exc:
                    logger.error("[%s] Gemini generation failed: %s", self.name, exc)
                    raise RuntimeError(f"Gemini generation failed: {exc}") from exc

        raise RuntimeError(f"No LLM backend available for provider={self._provider}.")

    async def _generate_nvidia(self, prompt: str, system_prompt: str) -> str:
        """Generate using NVIDIA NIM via ChatNVIDIA (streaming)."""
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        content_parts: list[str] = []

        def _stream() -> None:
            for chunk in self._nvidia_client.stream(messages):
                if chunk.content:
                    content_parts.append(chunk.content)

        await asyncio.to_thread(_stream)
        response = "".join(content_parts)
        return self._clean_response(response)

    async def _generate_gemini(self, prompt: str, system_prompt: str) -> str:
        """Generate using Google Gemini."""
        full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        response = await asyncio.to_thread(
            self._genai_model.generate_content, full_prompt
        )
        return self._clean_response(response.text)

    @staticmethod
    def _clean_response(text: str) -> str:
        """Strip markdown code fences and clean up LLM response."""
        text = text.strip()

        # Strip ```tsx or ```typescript or ``` fences
        if text.startswith("```"):
            lines = text.split("\n")
            # Remove first fence line
            if lines[0].startswith("```"):
                lines = lines[1:]
            # Remove last fence line
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines)

        return text.strip()
