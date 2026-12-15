"""Model providers, search backends and the page fetcher, against mocked HTTP."""

import json

import httpx
import pytest

from fake_news_detector.llm import spec_for
from fake_news_detector.providers.base import (
    LLMRequest,
    ModelUnavailableError,
    ProviderRequestError,
    TransientProviderError,
)
from fake_news_detector.providers.gemini import GeminiProvider
from fake_news_detector.providers.groq import GroqProvider
from fake_news_detector.tools.base import ToolError
from fake_news_detector.tools.fetch import SafeFetcher, UnsafeURL
from fake_news_detector.tools.search import ExaSearch, FallbackSearch, TavilySearch


def client(status: int, body: dict, seen: list):
    def handle(request: httpx.Request):
        seen.append(request)
        return httpx.Response(status, json=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def request(model: str) -> LLMRequest:
    return LLMRequest(spec_for(model), "system text", "user text", "test")


async def test_gemini_request():
    seen: list[httpx.Request] = []
    body = {
        "candidates": [{"content": {"parts": [{"text": "hidden", "thought": True}, {"text": '{"a":1}'}]}}],
        "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3, "thoughtsTokenCount": 2},
    }
    response = await GeminiProvider("secret-key", client(200, body, seen)).generate(request("gemini-3.8-flash"))

    assert response.text == '{"a":1}' and (response.input_tokens, response.output_tokens) == (7, 5)
    sent = json.loads(seen[0].content)
    assert seen[0].url.path == "/v1beta/models/gemini-3.8-flash:generateContent"
    assert seen[0].headers["x-goog-api-key"] == "secret-key" and "secret-key" not in str(seen[0].url)
    assert sent["systemInstruction"]["parts"][0]["text"] == "system text"
    assert sent["generationConfig"]["responseMimeType"] == "application/json"


async def test_groq_request():
    seen: list[httpx.Request] = []
    body = {"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 4, "completion_tokens": 2}}
    response = await GroqProvider("k", client(200, body, seen)).generate(request("gpt-oss-120b"))

    sent = json.loads(seen[0].content)
    assert sent["model"] == "openai/gpt-oss-120b" and sent["response_format"] == {"type": "json_object"}
    assert response.input_tokens == 4


@pytest.mark.parametrize("status,error", [
    (429, TransientProviderError), (503, TransientProviderError),
    (404, ModelUnavailableError), (400, ProviderRequestError),
])
async def test_http_failures_are_classified(status, error):
    provider = GeminiProvider("secret-key", client(status, {"error": "x"}, []))
    with pytest.raises(error) as caught:
        await provider.generate(request("gemini-3.6-flash"))
    assert "secret-key" not in str(caught.value)


async def test_a_daily_limit_is_not_retried():
    body = {"error": {"message": "Rate limit reached ... on tokens per day (TPD): Limit 200000"}}
    with pytest.raises(ModelUnavailableError, match="daily limit"):
        await GroqProvider("k", client(429, body, [])).generate(request("gpt-oss-120b"))


async def test_tavily_and_exa_return_page_text():
    seen: list[httpx.Request] = []
    tavily = client(200, {"results": [
        {"url": "https://a.example/1", "title": "A", "content": "snippet", "raw_content": "full page text",
         "published_date": "Tue, 11 Mar 2025 17:00:00 GMT"},
        {"url": "https://a.example/2", "title": "B", "content": "only a snippet", "raw_content": None},
        {"url": "file:///etc/passwd", "title": "bad"},
    ]}, seen)
    first, second = await TavilySearch(tavily, "tv-key")("bridge")
    assert (first.text, first.published) == ("full page text", "2025-03-11")
    assert second.text == "only a snippet"
    assert seen[0].headers["authorization"] == "Bearer tv-key"

    exa = client(200, {"results": [{"url": "https://b.example", "title": "C", "text": "body",
                                    "publishedDate": "2026-03-01T00:00:00.000Z"}]}, seen)
    (result,) = await ExaSearch(exa, "exa-key")("bridge")
    assert (result.text, result.published) == ("body", "2026-03-01")
    assert seen[1].headers["x-api-key"] == "exa-key"


async def test_a_spent_search_backend_is_skipped_for_the_rest_of_the_check():
    asked = []

    def backend(name, error=None):
        async def search(query):
            asked.append(name)
            if error:
                raise error
            return []

        return name, search

    chain = FallbackSearch([backend("tavily", ToolError("HTTP 432", lasting=True)), backend("exa")])
    await chain("one")
    await chain("two")
    assert asked == ["tavily", "exa", "exa"]
    with pytest.raises(ToolError, match="HTTP 503"):
        await FallbackSearch([backend("x", ToolError("HTTP 503"))])("q")


@pytest.mark.parametrize("url", [
    "http://localhost/admin", "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/",
    "http://10.0.0.5/", "http://[::1]/", "file:///etc/passwd", "http://user:pw@example.org/", "http://example.org:22/",
])
async def test_the_fetcher_refuses_anything_that_is_not_public_web(url):
    fetcher = SafeFetcher()  # the real network path, which must refuse before connecting
    with pytest.raises(UnsafeURL):
        await fetcher.fetch(url)
    await fetcher.close()


async def test_redirects_are_checked_and_robots_rules_are_followed():
    async def transport(url):
        if url.endswith("/robots.txt"):
            return 200, {}, b"User-agent: *\nDisallow: /private"
        return 302, {"location": "file:///etc/passwd"}, b""

    fetcher = SafeFetcher(transport=transport)
    with pytest.raises(UnsafeURL):
        await fetcher.fetch("https://example.org/redirect")
    with pytest.raises(ToolError, match="robots"):
        await fetcher.fetch("https://example.org/private/page")
