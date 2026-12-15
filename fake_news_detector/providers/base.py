from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import httpx


@dataclass(frozen=True)
class ModelSpec:
    id: str  # the name used in settings, e.g. "gpt-oss-120b"
    provider: str  # "gemini" or "groq"
    api_id: str  # what the provider receives, e.g. "openai/gpt-oss-120b"
    json_mode: bool = True
    max_output_tokens: int = 8192


@dataclass(frozen=True)
class LLMRequest:
    model: ModelSpec
    system: str
    user: str
    purpose: str
    json_output: bool = True
    web_search: bool = False
    max_output_tokens: int = 8192


@dataclass(frozen=True)
class GroundingSource:
    url: str
    title: str
    snippet: str


@dataclass(frozen=True)
class LLMResponse:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    sources: tuple[GroundingSource, ...] = field(default_factory=tuple)


class ProviderError(Exception):
    """A provider call failed."""


class TransientProviderError(ProviderError):
    """Worth retrying: rate limit, 5xx, timeout, network."""


class ModelUnavailableError(ProviderError):
    """This model cannot be used right now (not found, no access); try a fallback."""


class ProviderRequestError(ProviderError):
    """The request was refused; retrying the same request will not help."""


class Provider(Protocol):
    name: str

    async def generate(self, request: LLMRequest) -> LLMResponse: ...


def _message(response: httpx.Response) -> str:
    try:
        return ": " + str(response.json()["error"]["message"])[:300]
    except (ValueError, KeyError, TypeError):
        return ""


async def post_json(client: httpx.AsyncClient, url: str, headers: dict[str, str], body: dict) -> dict:
    """POST and map HTTP failures to the error types above. Error text never includes request headers."""
    try:
        response = await client.post(url, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        raise TransientProviderError("provider timeout") from exc
    except httpx.HTTPError as exc:
        raise TransientProviderError(f"provider network error: {type(exc).__name__}") from exc
    status = response.status_code
    if status == 200:
        try:
            return response.json()
        except ValueError as exc:
            raise TransientProviderError("provider returned non-JSON") from exc
    detail = response.text[:300]
    if status == 429 and "per day" in response.text.lower():
        raise ModelUnavailableError(f"daily limit reached{_message(response)}")
    if status in (408, 409, 429) or status >= 500:
        raise TransientProviderError(f"HTTP {status}{_message(response)}")
    if status in (401, 403, 404):
        raise ModelUnavailableError(f"HTTP {status}")
    # The model wrote something the provider could not parse; another attempt usually succeeds.
    # gpt-oss sometimes calls a tool that was never offered ("tool_use_failed"); asking again usually works.
    if any(code in response.text for code in ("json_validate_failed", "output_parse_failed", "tool_use_failed")):
        raise TransientProviderError("provider could not parse the model's output")
    raise ProviderRequestError(f"HTTP {status}: {detail}")
