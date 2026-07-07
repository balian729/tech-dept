"""Environment-based configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class SonarConfig:
    host: str
    token: str

    @classmethod
    def from_env(cls) -> "SonarConfig":
        return cls(
            host=os.environ.get("SONAR_HOST_URL", "http://localhost:9000").rstrip("/"),
            token=os.environ.get("SONAR_TOKEN", ""),
        )


# Default model. OpenRouter ids are namespaced `provider/model`; override with
# DEBT_AGENT_MODEL. Verify the exact slug against https://openrouter.ai/models.
DEFAULT_MODEL = "anthropic/claude-sonnet-4.5"


@dataclass(frozen=True)
class OpenRouterConfig:
    """LLM access via OpenRouter (OpenAI-compatible gateway) for the agentic parts:
    fix generation, false-positive triage, NL summaries."""

    api_key: str
    model: str
    base_url: str = "https://openrouter.ai/api/v1"
    referer: str = ""  # optional HTTP-Referer header, used by OpenRouter for ranking
    title: str = ""    # optional X-Title header

    @classmethod
    def from_env(cls) -> "OpenRouterConfig":
        return cls(
            api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            model=os.environ.get("DEBT_AGENT_MODEL", DEFAULT_MODEL),
            base_url=os.environ.get(
                "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
            ).rstrip("/"),
            referer=os.environ.get("OPENROUTER_REFERER", ""),
            title=os.environ.get("OPENROUTER_TITLE", "tech-debt-agent"),
        )


# Files we consider "code" for heuristics scanning.
CODE_EXTENSIONS = {
    ".py", ".java", ".kt", ".js", ".jsx", ".ts", ".tsx", ".go", ".rb",
    ".cs", ".cpp", ".c", ".h", ".rs", ".php", ".scala", ".swift",
}

SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "dist", "build", "target",
    "__pycache__", ".idea", ".vscode", "vendor",
}

# Triage thresholds (see SPECS §4).
STALE_TODO_DAYS = 180
HOT_FILE_WINDOW_DAYS = 180
GOD_FILE_LINES = 800
MAX_PR_DIFF_LINES = 300
