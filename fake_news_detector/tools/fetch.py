"""Fetch a public web page for reading.

Refuses anything that is not public http(s) (including redirects and DNS answers that point inside
the network), honours robots.txt, identifies itself, and never logs in or works around a block.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import ClassVar
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpcore

from .base import ToolError

USER_AGENT = "VeritasAI-FactChecker/0.1"
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 5
TIMEOUTS = {"connect": 8.0, "read": 12.0, "write": 8.0, "pool": 8.0}


class UnsafeURL(ToolError):
    pass


def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeURL("only http(s) URLs are allowed")
    if parts.username or parts.password:
        raise UnsafeURL("URLs with credentials are not allowed")
    if parts.port not in (None, 80, 443):
        raise UnsafeURL("only ports 80 and 443 are allowed")
    return url


Resolver = Callable[[str, int], Awaitable[list[str]]]


async def resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


class GuardedBackend(httpcore.AsyncNetworkBackend):
    """Resolves, checks every address is public, then connects to that exact address (no rebinding)."""

    def __init__(self, resolver: Resolver = resolve, inner: httpcore.AsyncNetworkBackend | None = None):
        self._resolve = resolver
        self._inner = inner or httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            addresses = await self._resolve(host, port)
        except OSError as exc:
            raise httpcore.ConnectError(f"cannot resolve {host}") from exc
        if not addresses or not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
            raise UnsafeURL(f"{host} does not resolve to a public address")
        return await self._inner.connect_tcp(
            addresses[0], port, timeout=timeout, local_address=local_address, socket_options=socket_options
        )

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise UnsafeURL("unix sockets are not allowed")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _Extractor(HTMLParser):
    _SKIP: ClassVar[set[str]] = {"script", "style", "noscript", "template", "svg", "nav", "footer", "form"}
    _BLOCK: ClassVar[set[str]] = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "article", "section", "blockquote"}
    _VOID: ClassVar[set[str]] = {"br", "img", "meta", "link", "input", "hr", "source", "area", "base", "col", "embed", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.published = ""
        self.publisher = ""
        self.parts: list[str] = []
        self._hidden: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key in ("article:published_time", "datepublished", "date", "citation_publication_date"):
                self.published = self.published or a.get("content", "")[:40]
            elif key == "og:site_name":
                self.publisher = a.get("content", "")[:120]
        if tag in self._VOID:
            if tag == "br":
                self.parts.append("\n")
            return
        style = a.get("style", "").replace(" ", "").lower()
        if self._hidden or tag in self._SKIP or "hidden" in a or "display:none" in style:
            self._hidden.append(tag)
        elif tag == "title":
            self._in_title = True
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._hidden:
            while self._hidden.pop() != tag:
                pass
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._hidden:
            self.parts.append(data)


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    text: str
    published: str = ""
    publisher: str = ""


def extract(url: str, body: str, content_type: str) -> Page:
    if "html" not in content_type:
        return Page(url, "", body.strip())
    parser = _Extractor()
    parser.feed(body)
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    text = "\n".join(line for line in lines if line)
    return Page(url, " ".join(parser.title.split()), text, parser.published, parser.publisher)


# (url) -> (status, lower-cased headers, body)
Transport = Callable[[str], Awaitable[tuple[int, dict[str, str], bytes]]]


class SafeFetcher:
    def __init__(self, transport: Transport | None = None):
        self._pool: httpcore.AsyncConnectionPool | None = None
        self._transport = transport or self._http
        self._robots: dict[str, RobotFileParser] = {}

    async def _http(self, url: str) -> tuple[int, dict[str, str], bytes]:
        if self._pool is None:
            self._pool = httpcore.AsyncConnectionPool(network_backend=GuardedBackend())
        headers = [(b"User-Agent", USER_AGENT.encode()), (b"Accept", b"text/html,text/plain;q=0.9,*/*;q=0.5")]
        try:
            async with self._pool.stream("GET", url, headers=headers, extensions={"timeout": TIMEOUTS}) as response:
                body = bytearray()
                async for chunk in response.aiter_stream():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        break
                got = {k.decode().lower(): v.decode("latin-1") for k, v in response.headers}
                return response.status, got, bytes(body[:MAX_BYTES])
        except (httpcore.NetworkError, httpcore.TimeoutException, httpcore.ProtocolError, UnicodeError) as exc:
            raise ToolError(f"fetch failed: {type(exc).__name__}") from exc

    async def _allowed_by_robots(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        rules = self._robots.get(origin)
        if rules is None:
            rules = RobotFileParser()
            status, _, body = await self._transport(origin + "/robots.txt")
            if status == 200:
                rules.parse(body.decode("utf-8", "replace").splitlines())
            elif status in (401, 403) or status >= 500:
                rules.parse(["User-agent: *", "Disallow: /"])
            else:
                rules.parse([])
            self._robots[origin] = rules
        return rules.can_fetch(USER_AGENT, url)

    async def fetch(self, url: str) -> Page:
        for _ in range(MAX_REDIRECTS + 1):
            check_url(url)
            if not await self._allowed_by_robots(url):
                raise ToolError("the site's robots.txt does not allow automated reading")
            status, headers, body = await self._transport(url)
            if status in (301, 302, 303, 307, 308) and headers.get("location"):
                url = urljoin(url, headers["location"])
                continue
            if status != 200:
                raise ToolError(f"HTTP {status}")
            content_type = headers.get("content-type", "").lower()
            if not any(t in content_type for t in ("text/html", "text/plain", "application/xhtml")):
                raise ToolError(f"unsupported content type: {content_type or 'unknown'}")
            charset = content_type.partition("charset=")[2].split(";")[0].strip() or "utf-8"
            try:
                text = body.decode(charset, "replace")
            except LookupError:
                text = body.decode("utf-8", "replace")
            return extract(url, text, content_type)
        raise ToolError("too many redirects")

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
