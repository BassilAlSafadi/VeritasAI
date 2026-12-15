"""What the agent must reply with, and the fact-check result the app shows."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Verdict(StrEnum):
    TRUE = "TRUE"
    MOSTLY_TRUE = "MOSTLY_TRUE"
    MISLEADING = "MISLEADING"
    PARTLY_FALSE = "PARTLY_FALSE"
    FALSE = "FALSE"
    UNVERIFIED = "UNVERIFIED"


def _verdict(value: object) -> object:
    """Accept "Mostly true", "mostly-true" and the like."""
    if isinstance(value, str):
        return value.strip().upper().replace(" ", "_").replace("-", "_")
    return value


# ── the agent's reply ────────────────────────────────────────────────────────


class CitedSource(Model):
    source_id: str
    quote: str = ""
    stance: Literal["supports", "contradicts"] = "supports"

    @field_validator("stance", mode="before")
    @classmethod
    def _stance(cls, value: object) -> str:
        text = str(value or "").lower()
        return "contradicts" if text.startswith(("contra", "refut", "against", "disput")) else "supports"


class ClaimAnswer(Model):
    claim: str
    verdict: Verdict
    explanation: str = ""
    sources: list[CitedSource] = Field(default_factory=list)

    normalize_verdict = field_validator("verdict", mode="before")(_verdict)


class AgentReply(Model):
    action: Literal["search", "answer"]
    queries: list[str] = Field(default_factory=list)
    verdict: Verdict | None = None
    summary: str = ""
    claims: list[ClaimAnswer] = Field(default_factory=list)

    normalize_verdict = field_validator("verdict", mode="before")(_verdict)


# ── the result ───────────────────────────────────────────────────────────────


class Source(Model):
    id: str
    title: str
    url: str
    domain: str
    published: str = ""


class Evidence(Model):
    source: Source
    quote: str = ""  # only kept when it really appears in the source's text
    stance: Literal["supports", "contradicts"]


class ClaimResult(Model):
    text: str
    verdict: Verdict
    explanation: str
    evidence: list[Evidence] = Field(default_factory=list)


class FactCheck(Model):
    verdict: Verdict
    summary: str
    claims: list[ClaimResult] = Field(default_factory=list)
    error: str = ""  # set when the check could not run; the rest is then empty
    model: str = ""
    searches: list[str] = Field(default_factory=list)

    @property
    def sources(self) -> list[Source]:
        """Every source the verdict rests on, once each, in order of first citation."""
        found: dict[str, Source] = {}
        for claim in self.claims:
            for item in claim.evidence:
                found.setdefault(item.source.url, item.source)
        return list(found.values())
