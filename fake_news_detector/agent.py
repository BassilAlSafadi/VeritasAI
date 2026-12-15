"""The fact-checking agent: one model, one system prompt, and a web search it can call a few times.

    news ─► agent ─► search ─► agent ─► … ─► verdict with the sources that decided it

The model never sees a URL it could invent its way out of: it cites search results by id, and this
code turns those ids into the real links. Quotes are kept only if they appear in the source's text,
and a verdict that cites no source is downgraded to UNVERIFIED.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .config import Settings
from .llm import LLM, BadOutput, NoModelAvailable
from .providers.gemini import GeminiProvider
from .providers.groq import GroqProvider
from .schemas import AgentReply, ClaimResult, Evidence, FactCheck, Source, Verdict
from .tools.base import SearchResult, ToolError
from .tools.fetch import SafeFetcher
from .tools.search import ExaSearch, FallbackSearch, Search, TavilySearch

SYSTEM_PROMPT = (Path(__file__).parent / "system_prompt.md").read_text("utf-8")
SHOWN_CHARS = 2_500  # of each result's text, in the prompt
_TAGS = re.compile(r"</?\s*(news|search_results|source)\b[^>]*>", re.IGNORECASE)

Progress = Callable[[str], None]


def clean_untrusted(text: str) -> str:
    """NFKC-normalize, strip invisible characters, and remove tags that could close our data blocks."""
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf"))
    return _TAGS.sub("[tag removed]", text)


def _comparable(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = text.translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"}))
    return " ".join(text.split())


def quote_in(quote: str, text: str) -> bool:
    """Whether every part of the quote (split at ellipses) appears in the text, ignoring case and spacing."""
    parts = [p.strip(" .\"'") for p in re.split(r"\.\.\.|…", _comparable(quote))]
    parts = [p for p in parts if len(p) >= 12]
    haystack = _comparable(text)
    return bool(parts) and all(p in haystack for p in parts)


class FactChecker:
    def __init__(self, settings: Settings, llm: LLM, search: Search, fetcher: SafeFetcher | None = None,
                 today: date | None = None):
        self.settings = settings
        self.llm = llm
        self.search = search
        self.fetcher = fetcher
        self.today = today or date.today()

    async def check(self, text: str = "", url: str = "", progress: Progress = lambda _: None) -> FactCheck:
        try:
            return await self._check(text, url, progress)
        except ToolError as exc:
            return self._failed(f"The page could not be read: {exc}.")
        except (NoModelAvailable, BadOutput) as exc:
            return self._failed(str(exc))

    @staticmethod
    def _failed(message: str) -> FactCheck:
        return FactCheck(verdict=Verdict.UNVERIFIED, summary="", error=message)

    async def _check(self, text: str, url: str, progress: Progress) -> FactCheck:
        title = ""
        if url and not text:
            if self.fetcher is None:
                raise ToolError("reading links is not available")
            progress("Reading the article…")
            page = await self.fetcher.fetch(url)
            text, title = page.text, page.title
        news = clean_untrusted(text)[: self.settings.max_article_chars].strip()
        if not news:
            return self._failed("There is no text to check.")
        if title:
            news = f"Title: {clean_untrusted(title)}\n\n{news}"

        results: list[SearchResult] = []
        searches: list[str] = []
        rounds_left = self.settings.max_search_rounds
        progress("Reading the story…")
        for _ in range(self.settings.max_search_rounds + 2):
            reply, model = await self.llm.json(SYSTEM_PROMPT, self._prompt(news, results, rounds_left), AgentReply)
            if reply.action == "answer" and reply.verdict is not None:
                progress("Writing the verdict…")
                return self._result(reply, results, model, searches)
            if reply.action == "search" and rounds_left > 0:
                rounds_left -= 1
                queries = [q.strip() for q in reply.queries if q.strip() and q.strip() not in searches]
                queries = queries[: self.settings.max_queries_per_round]
                if queries:
                    progress("Searching the web…")
                    searches += queries
                    results += self._new(results, await self._search_all(queries))
                progress("Weighing the evidence…")
            else:
                rounds_left = 0  # it must answer on the next turn
        raise BadOutput("The agent did not reach a verdict.")

    async def _search_all(self, queries: list[str]) -> list[SearchResult]:
        found = await asyncio.gather(*(self.search(q) for q in queries), return_exceptions=True)
        return [r for batch in found if isinstance(batch, list) for r in batch]

    @staticmethod
    def _new(known: list[SearchResult], fresh: list[SearchResult]) -> list[SearchResult]:
        seen = {r.url for r in known}
        added = []
        for r in fresh:
            if r.url not in seen and r.text.strip():
                seen.add(r.url)
                added.append(r)
        return added

    def _prompt(self, news: str, results: list[SearchResult], rounds_left: int) -> str:
        if rounds_left > 0:
            turn = f"Searches left: {rounds_left} (each with up to {self.settings.max_queries_per_round} queries)."
        else:
            turn = "No searches left. Answer now with the evidence you have."
        blocks = []
        for i, r in enumerate(results, 1):
            published = f"\nPublished: {r.published}" if r.published else ""
            body = clean_untrusted(r.text[:SHOWN_CHARS])
            blocks.append(f'<source id="S{i}">\nTitle: {clean_untrusted(r.title)}\nURL: {r.url}{published}\n{body}\n</source>')
        evidence = "\n\n".join(blocks) if blocks else "(none yet)"
        return (
            f"Today's date: {self.today.isoformat()}\n{turn}\n\n"
            f"<news>\n{news}\n</news>\n\n<search_results>\n{evidence}\n</search_results>"
        )

    def _result(self, reply: AgentReply, results: list[SearchResult], model: str, searches: list[str]) -> FactCheck:
        by_id = {f"S{i}": r for i, r in enumerate(results, 1)}
        claims = []
        for answer in reply.claims:
            evidence = []
            for cited in answer.sources:
                r = by_id.get(cited.source_id.strip().upper())
                if r is None or any(e.source.url == r.url and e.stance == cited.stance for e in evidence):
                    continue
                quote = cited.quote.strip() if quote_in(cited.quote, clean_untrusted(r.text[:SHOWN_CHARS])) else ""
                source = Source(id=cited.source_id.upper(), title=r.title or _domain(r.url), url=r.url,
                                domain=_domain(r.url), published=r.published)
                evidence.append(Evidence(source=source, quote=quote, stance=cited.stance))
            verdict, explanation = answer.verdict, answer.explanation.strip()
            if verdict is not Verdict.UNVERIFIED and not evidence:
                verdict = Verdict.UNVERIFIED
                explanation = "No source backed a verdict on this claim, so it is marked unverified."
            claims.append(ClaimResult(text=answer.claim.strip(), verdict=verdict, explanation=explanation,
                                      evidence=evidence))
        overall = reply.verdict or Verdict.UNVERIFIED
        if all(c.verdict is Verdict.UNVERIFIED for c in claims):
            overall = Verdict.UNVERIFIED
        return FactCheck(verdict=overall, summary=reply.summary.strip(), claims=claims, model=model,
                         searches=searches)


def _domain(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


@asynccontextmanager
async def open_checker(settings: Settings) -> AsyncIterator[FactChecker]:
    """A checker wired to the real model providers, search backends and page fetcher."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(settings.model_timeout_s)) as http:
        providers = {}
        if settings.gemini_api_key:
            providers["gemini"] = GeminiProvider(settings.gemini_api_key, http)
        if settings.groq_api_key:
            providers["groq"] = GroqProvider(settings.groq_api_key, http)
        backends: list[tuple[str, Search]] = []
        if settings.tavily_api_key:
            backends.append(("tavily", TavilySearch(http, settings.tavily_api_key)))
        if settings.exa_api_key:
            backends.append(("exa", ExaSearch(http, settings.exa_api_key)))
        fetcher = SafeFetcher()
        try:
            yield FactChecker(settings, LLM(settings, providers), FallbackSearch(backends), fetcher)
        finally:
            await fetcher.close()
