"""Gemini API over REST (`models/{model}:generateContent`).

The request shape has not been checked against Google's current reference in this environment;
confirm it with a live key. Sampling parameters are left at the model defaults on purpose.
"""

from __future__ import annotations

import httpx

from .base import GroundingSource, LLMRequest, LLMResponse, ProviderRequestError, TransientProviderError, post_json


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, client: httpx.AsyncClient, base_url: str = "https://generativelanguage.googleapis.com"):
        self._api_key = api_key
        self._client = client
        self._base_url = base_url.rstrip("/")

    async def generate(self, request: LLMRequest) -> LLMResponse:
        config: dict = {"maxOutputTokens": min(request.max_output_tokens, request.model.max_output_tokens)}
        body: dict = {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": [{"role": "user", "parts": [{"text": request.user}]}],
            "generationConfig": config,
        }
        if request.web_search:
            body["tools"] = [{"google_search": {}}]
        elif request.json_output and request.model.json_mode:
            config["responseMimeType"] = "application/json"
        data = await post_json(
            self._client,
            f"{self._base_url}/v1beta/models/{request.model.api_id}:generateContent",
            {"x-goog-api-key": self._api_key},
            body,
        )
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
            raise ProviderRequestError(f"Gemini returned no answer: {reason}")
        candidate = candidates[0]
        if candidate.get("finishReason") == "MAX_TOKENS":
            raise TransientProviderError("Gemini output was cut off at the token limit")
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        usage = data.get("usageMetadata") or {}
        return LLMResponse(
            text=text,
            input_tokens=usage.get("promptTokenCount", 0),
            output_tokens=usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
            sources=_grounding(candidate.get("groundingMetadata") or {}),
        )


def _grounding(metadata: dict) -> tuple[GroundingSource, ...]:
    chunks = metadata.get("groundingChunks") or []
    snippets: dict[int, list[str]] = {}
    for support in metadata.get("groundingSupports") or []:
        segment = (support.get("segment") or {}).get("text", "")
        for index in support.get("groundingChunkIndices") or []:
            snippets.setdefault(index, []).append(segment)
    sources = []
    for index, chunk in enumerate(chunks):
        web = chunk.get("web") or {}
        if web.get("uri"):
            sources.append(GroundingSource(web["uri"], web.get("title", ""), " ".join(snippets.get(index, []))))
    return tuple(sources)
