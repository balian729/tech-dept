"""Offline tests for the OpenRouter client: config from env, guard rails. No network."""

import pytest

from debt_agent.config import DEFAULT_MODEL, OpenRouterConfig
from debt_agent.llm import LLMClient, LLMError


def test_config_defaults(monkeypatch):
    for var in ("DEBT_AGENT_MODEL", "OPENROUTER_BASE_URL", "OPENROUTER_REFERER"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    cfg = OpenRouterConfig.from_env()
    assert cfg.model == DEFAULT_MODEL
    assert cfg.base_url == "https://openrouter.ai/api/v1"
    assert cfg.api_key == "sk-or-test"


def test_model_override_from_env(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("DEBT_AGENT_MODEL", "openai/gpt-4.1")
    assert LLMClient().model == "openai/gpt-4.1"


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(LLMError, match="OPENROUTER_API_KEY"):
        LLMClient()
