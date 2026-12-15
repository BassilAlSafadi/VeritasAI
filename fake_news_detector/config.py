"""Settings from the environment. Keys come only from the environment (or .env) and are never logged."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"  # .env next to pyproject.toml
PLACEHOLDER = "paste-your-"


def load_env_file(path: Path = ENV_FILE) -> None:
    """Add KEY=VALUE lines to the environment. Existing variables win; unfilled placeholders are skipped."""
    if not path.is_file():
        return
    for line in path.read_text("utf-8-sig").splitlines():
        name, separator, value = line.strip().partition("=")
        name, value = name.strip(), value.strip().strip("\"'").strip()
        filled = separator and value and not name.startswith("#") and not value.startswith(PLACEHOLDER)
        if filled and not os.environ.get(name):
            os.environ[name] = value


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = field(default="", repr=False)
    groq_api_key: str = field(default="", repr=False)
    tavily_api_key: str = field(default="", repr=False)
    exa_api_key: str = field(default="", repr=False)
    # The agent's model, then the models tried in order if it cannot answer.
    model: str = "gemini-3-flash-preview"
    fallback_models: tuple[str, ...] = ("gemini-3.6-flash", "gpt-oss-120b", "gemini-3.8-flash")
    max_search_rounds: int = 3  # how many times the agent may search before it must answer
    max_queries_per_round: int = 3
    model_timeout_s: float = 90.0
    max_article_chars: int = 30_000

    @property
    def can_search(self) -> bool:
        return bool(self.tavily_api_key or self.exa_api_key)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env
        d = cls()

        def num(name: str, default: float) -> float:
            raw = e.get(name, "").strip()
            return float(raw) if raw else default

        fallbacks = e.get("VERITAS_FALLBACK_MODELS")
        return cls(
            gemini_api_key=e.get("GEMINI_API_KEY", ""),
            groq_api_key=e.get("GROQ_API_KEY", ""),
            tavily_api_key=e.get("TAVILY_API_KEY", ""),
            exa_api_key=e.get("EXA_API_KEY", ""),
            model=e.get("VERITAS_MODEL") or d.model,
            fallback_models=(
                tuple(m.strip() for m in fallbacks.split(",") if m.strip()) if fallbacks is not None
                else d.fallback_models
            ),
            max_search_rounds=int(num("VERITAS_MAX_SEARCH_ROUNDS", d.max_search_rounds)),
            max_queries_per_round=int(num("VERITAS_MAX_QUERIES_PER_ROUND", d.max_queries_per_round)),
            model_timeout_s=num("VERITAS_MODEL_TIMEOUT_S", d.model_timeout_s),
        )
