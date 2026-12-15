"""Types shared by the search backends and the page fetcher."""

from __future__ import annotations

from dataclasses import dataclass


class ToolError(Exception):
    def __init__(self, message: str, lasting: bool = False):
        """`lasting` means asking again during this check cannot help (bad key, credits used up)."""
        super().__init__(message)
        self.lasting = lasting


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str
    text: str  # the page text the search provider returned, or its snippet
    published: str = ""
