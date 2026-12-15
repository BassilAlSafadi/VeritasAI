"""Web search for the agent: Tavily first, Exa if Tavily cannot answer."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from email.utils import parsedate_to_datetime

import httpx

from .base import SearchResult, ToolError
from .fetch import USER_AGENT

log = logging.getLogger("fake_news_detector.search")

RESULTS = 5
PAGE_CHARS = 8_000
# Bad key, no access, or credits used up: asking again in the same check is pointless.
LASTING_STATUSES = {401, 402, 403, 432, 433}

Search = Callable[[str], Awaitable[list[SearchResult]]]


async def _post(client: httpx.AsyncClient, url: str, headers: dict[str, str], body: dict) -> list[dict]:
    try:
        response = await client.post(url, headers={"User-Agent": USER_AGENT, **headers}, json=body, timeout=30)
    except httpx.HTTPError as exc:
        raise ToolError(f"network error: {type(exc).__name__}") from exc
    status = response.status_code
    if status != 200:
        raise ToolError(f"HTTP {status}", lasting=status in LASTING_STATUSES)
    try:
        items = response.json()["results"]
        return [i for i in items if str(i.get("url", "")).startswith(("http://", "https://"))]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ToolError("unexpected response") from exc


def _day(value: str | None) -> str:
    """Both ISO 8601 and RFC 2822 dates, reduced to YYYY-MM-DD."""
    if not value:
        return ""
    if value[:4].isdigit():
        return value[:10]
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return ""


class TavilySearch:
    def __init__(self, client: httpx.AsyncClient, api_key: str):
        self._client = client
        self._api_key = api_key

    async def __call__(self, query: str) -> list[SearchResult]:
        items = await _post(
            self._client,
            "https://api.tavily.com/search",
            {"Authorization": f"Bearer {self._api_key}"},
            {"query": query, "max_results": RESULTS, "search_depth": "basic", "include_raw_content": "text",
             "include_published_date": True},
        )
        return [
            SearchResult(i["url"], i.get("title") or "", (i.get("raw_content") or i.get("content") or "")[:PAGE_CHARS],
                         _day(i.get("published_date")))
            for i in items
        ]


class ExaSearch:
    def __init__(self, client: httpx.AsyncClient, api_key: str):
        self._client = client
        self._api_key = api_key

    async def __call__(self, query: str) -> list[SearchResult]:
        items = await _post(
            self._client,
            "https://api.exa.ai/search",
            {"x-api-key": self._api_key},
            {"query": query, "numResults": RESULTS, "type": "auto",
             "contents": {"text": {"maxCharacters": PAGE_CHARS}}},
        )
        return [SearchResult(i["url"], i.get("title") or "", i.get("text") or "", _day(i.get("publishedDate")))
                for i in items]


class FallbackSearch:
    """Try backends in order. One that cannot recover is not asked again during this check."""

    def __init__(self, backends: list[tuple[str, Search]]):
        self.backends = backends
        self._down: set[str] = set()

    async def __call__(self, query: str) -> list[SearchResult]:
        errors = []
        for name, backend in self.backends:
            if name in self._down:
                continue
            try:
                return await backend(query)
            except ToolError as exc:
                errors.append(f"{name}: {exc}")
                if exc.lasting:
                    self._down.add(name)
                    log.warning("search backend %s is unavailable for this check: %s", name, str(exc)[:300])
        raise ToolError("no web search backend could serve the query: " + ("; ".join(errors) or "none configured"))
