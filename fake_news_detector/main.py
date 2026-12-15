"""Check a story from the command line.

    uv run python -m fake_news_detector.main "A claim or article text"
    uv run python -m fake_news_detector.main --file article.txt
    uv run python -m fake_news_detector.main --url https://example.org/story
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from fake_news_detector.agent import open_checker
from fake_news_detector.config import Settings, load_env_file
from fake_news_detector.schemas import FactCheck


async def check(settings: Settings, text: str = "", url: str = "") -> FactCheck:
    async with open_checker(settings) as checker:
        return await checker.check(text=text, url=url, progress=lambda line: print(line, file=sys.stderr))


def show(result: FactCheck) -> None:
    if result.error:
        print(f"Could not check this: {result.error}")
        return
    print(f"VERDICT: {result.verdict.value}\n\n{result.summary}\n")
    for claim in result.claims:
        print(f"[{claim.verdict.value}] {claim.text}\n  {claim.explanation}")
        for item in claim.evidence:
            print(f"  {'+' if item.stance == 'supports' else '-'} {item.source.title} ({item.source.url})")
            if item.quote:
                print(f'      "{item.quote}"')
        print()
    print(f"Model: {result.model}. Searches: {'; '.join(result.searches) or 'none'}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fact-check an article or claim.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("text", nargs="?", help="claim or article text")
    source.add_argument("--file", type=Path, help="read the article from a UTF-8 text file")
    source.add_argument("--url", help="fetch and check a public web page")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    load_env_file()
    settings = Settings.from_env()
    if not (settings.gemini_api_key or settings.groq_api_key):
        print("No model key is set. Paste GEMINI_API_KEY into .env.", file=sys.stderr)
        return 2
    try:
        text = args.file.read_text("utf-8") if args.file else (args.text or "")
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    result = asyncio.run(check(settings, text=text, url=args.url or ""))
    if args.json:
        print(result.model_dump_json(indent=2))
    else:
        show(result)
    return 1 if result.error else 0


if __name__ == "__main__":
    raise SystemExit(main())
