"""Thin LLM client over OpenRouter (OpenAI-compatible gateway).

OpenRouter is used as the single LLM provider for the agentic parts of the pipeline
(fix generation, false-positive triage, NL summaries — still to be built on top of
this client). It speaks the OpenAI API, so we drive it with the `openai` SDK pointed
at the OpenRouter base URL; the model is namespaced `provider/model` and comes from
config (env DEBT_AGENT_MODEL), never hardcoded at call sites.

Env: OPENROUTER_API_KEY (required), DEBT_AGENT_MODEL, OPENROUTER_BASE_URL,
OPENROUTER_REFERER, OPENROUTER_TITLE.
"""

from __future__ import annotations

from .config import OpenRouterConfig


class LLMError(RuntimeError):
    """Raised for missing key/dependency or an upstream OpenRouter error."""


class LLMClient:
    def __init__(self, config: OpenRouterConfig | None = None):
        self.config = config or OpenRouterConfig.from_env()
        if not self.config.api_key:
            raise LLMError(
                "OPENROUTER_API_KEY is not set — required for LLM calls via OpenRouter"
            )
        self._client = None  # lazy: don't import openai until first use

    @property
    def model(self) -> str:
        return self.config.model

    def _openai(self):
        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as exc:  # pragma: no cover - env-dependent
                raise LLMError(
                    "The 'openai' package is required (pip install openai)"
                ) from exc
            headers = {}
            if self.config.referer:
                headers["HTTP-Referer"] = self.config.referer
            if self.config.title:
                headers["X-Title"] = self.config.title
            self._client = OpenAI(
                base_url=self.config.base_url,
                api_key=self.config.api_key,
                default_headers=headers or None,
            )
        return self._client

    def complete(
        self,
        prompt: str,
        system: str | None = None,
        model: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> str:
        """Single-turn completion. Returns the assistant text.

        `model` overrides the configured default per call; `temperature` defaults to
        0.0 because fix generation and triage want deterministic, reproducible output.
        """
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        try:
            response = self._openai().chat.completions.create(
                model=model or self.config.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except Exception as exc:  # surface a clean error to CLI/API callers
            raise LLMError(f"OpenRouter request failed: {exc}") from exc
        return (response.choices[0].message.content or "").strip()
