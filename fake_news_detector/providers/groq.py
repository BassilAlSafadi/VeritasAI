"""Groq chat completions (OpenAI-compatible).

Also serves gpt-oss browser search.

JSON Object Mode is used rather than strict `json_schema`: the output is validated locally either
way, and strict mode would force every agent schema into Groq's restricted subset.
"""

from __future__ import annotations

import httpx

from .base import (
    GroundingSource,
    LLMRequest,
    LLMResponse,
    ProviderRequestError,
    TransientProviderError,
    post_json,
)


def _searched(executed_tools: list[dict]) -> tuple[GroundingSource, ...]:
    """Result links only. Page text is read by our own fetcher, which keeps provenance checkable."""
    found: dict[str, GroundingSource] = {}
    for tool in executed_tools:
        for result in (tool.get("search_results") or {}).get("results") or []:
            url = result.get("url", "")
            if url.startswith(("http://", "https://")):
                found.setdefault(url, GroundingSource(url, result.get("title", ""), ""))
    return tuple(found.values())


class GroqProvider:
    name = "groq"

    def __init__(self, api_key: str, client: httpx.AsyncClient, base_url: str = "https://api.groq.com/openai/v1"):
        self._api_key = api_key
        self._client = client
        self._base_url = base_url.rstrip("/")

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if request.web_search and "gpt-oss" not in request.model.api_id:
            raise ProviderRequestError("only gpt-oss models have browser search on Groq")
        body: dict = {
            "model": request.model.api_id,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            # The default (1024) truncates JSON once reasoning tokens are counted.
            "max_completion_tokens": min(request.max_output_tokens, request.model.max_output_tokens),
        }
        if "gpt-oss" in request.model.api_id:
            body["include_reasoning"] = False
        if request.web_search:
            # Low effort: enough to get result links, at a fraction of the tokens.
            body |= {"tools": [{"type": "browser_search"}], "tool_choice": "required", "reasoning_effort": "low"}
        elif request.json_output and request.model.json_mode:
            body["response_format"] = {"type": "json_object"}
        data = await post_json(
            self._client, f"{self._base_url}/chat/completions", {"Authorization": f"Bearer {self._api_key}"}, body
        )
        choices = data.get("choices") or []
        if not choices:
            raise TransientProviderError("Groq returned no choices")
        if choices[0].get("finish_reason") == "length":
            raise TransientProviderError("Groq output was cut off at the token limit")
        usage = data.get("usage") or {}
        message = choices[0].get("message") or {}
        return LLMResponse(
            sources=_searched(message.get("executed_tools") or []),
            text=message.get("content") or "",
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
        )
