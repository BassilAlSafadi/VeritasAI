"""Calls the agent's model: retries, a timeout per call, fallback models, and JSON validation."""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from collections.abc import Awaitable, Callable

from pydantic import BaseModel, ValidationError

from fake_news_detector.config import Settings
from fake_news_detector.providers.base import (
    LLMRequest,
    ModelSpec,
    ModelUnavailableError,
    Provider,
    ProviderError,
    TransientProviderError,
)

log = logging.getLogger("fake_news_detector.llm")

RETRIES = 2
# Model names whose provider id differs from the name used in settings.
API_IDS = {"gpt-oss-120b": "openai/gpt-oss-120b", "gpt-oss-20b": "openai/gpt-oss-20b"}


class NoModelAvailable(Exception):
    """Every model in the chain failed."""


class BadOutput(Exception):
    """The model kept returning output that does not match the schema."""


def spec_for(model: str) -> ModelSpec:
    provider = "gemini" if model.startswith(("gemini", "gemma")) else "groq"
    return ModelSpec(model, provider, API_IDS.get(model, model), json_mode=not model.startswith("gemma"))


def parse_json[T: BaseModel](text: str, schema: type[T]) -> T:
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fenced:
        cleaned = fenced.group(1)
    elif not cleaned.startswith("{") and "{" in cleaned:
        cleaned = cleaned[cleaned.index("{") : cleaned.rindex("}") + 1]
    return schema.model_validate(json.loads(cleaned))


class LLM:
    def __init__(
        self,
        settings: Settings,
        providers: dict[str, Provider],
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        names = (settings.model, *settings.fallback_models)
        self.chain = [s for s in map(spec_for, dict.fromkeys(names)) if s.provider in providers]
        self._providers = providers
        self._timeout = settings.model_timeout_s
        self._sleep = sleep

    async def text(self, system: str, user: str) -> tuple[str, str]:
        """The reply and the model that wrote it. Tries each model in the chain until one answers."""
        if not self.chain:
            raise NoModelAvailable("No API key for any configured model.")
        last: Exception | None = None
        for spec in list(self.chain):
            request = LLMRequest(spec, system, user, "fact_check", json_output=True)
            for attempt in range(RETRIES + 1):
                try:
                    response = await asyncio.wait_for(self._providers[spec.provider].generate(request), self._timeout)
                    return response.text, spec.id
                except TimeoutError:
                    last = TransientProviderError(f"no answer within {self._timeout:.0f}s")
                    break  # waiting again is worse than trying the next model
                except TransientProviderError as exc:
                    last = exc
                    if attempt < RETRIES:
                        await self._sleep(2**attempt * (1 + random.random() / 2))
                        continue
                except ProviderError as exc:
                    last = exc
                break
            log.warning("model failed model=%s error=%s", spec.id, last)
            if isinstance(last, (ModelUnavailableError, TransientProviderError)) and len(self.chain) > 1:
                self.chain.remove(spec)  # do not wait on it again during this check
        reason = str(last).split(":")[0].strip() or type(last).__name__  # no raw provider JSON on screen
        raise NoModelAvailable(f"No AI model could answer right now ({reason}). Please try again in a minute.")

    async def json[T: BaseModel](self, system: str, user: str, schema: type[T]) -> tuple[T, str]:
        """Generate and validate JSON, with one repair attempt."""
        prompt, error = user, ""
        for _ in range(2):
            reply, model = await self.text(system, prompt)
            try:
                return parse_json(reply, schema), model
            except (ValueError, ValidationError) as exc:
                error = str(exc)[:600]
                prompt = (f"{user}\n\nYour previous reply was rejected: {error}\n"
                          "Reply with only one JSON object in the required format.")
        raise BadOutput(f"The model's reply did not match the required format: {error}")
