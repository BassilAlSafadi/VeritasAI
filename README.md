# Veritas: fake news detector

A desktop app (PySide6) that checks whether a piece of news is correct. Paste a story, a claim or a
link. One AI agent searches the web, then the app shows a colour-coded verdict for the whole story
and for each claim, with the quoted evidence and the sources that decided it.

## Get started

You need Python 3.12+, [uv](https://docs.astral.sh/uv/), and these keys:

| Key | Needed for |
| --- | --- |
| `GEMINI_API_KEY` | The agent's model (required, unless you only use Groq) |
| `TAVILY_API_KEY` and/or `EXA_API_KEY` | Web search (at least one, or the agent has nothing to cite) |
| `GROQ_API_KEY` | Optional: lets `gpt-oss-120b` act as a fallback model |

```bash
uv sync
cp .env.example .env           # then paste your keys into .env
uv run veritas                 # start the app (same as: uv run python -m fake_news_detector)
```

`.env` is gitignored. The app shows a warning on the first screen if a key is missing.

Other commands:

```bash
uv run python -m fake_news_detector.main "The claim or article text"   # command line
uv run python -m fake_news_detector.main --file article.txt
uv run python -m fake_news_detector.main --url https://example.org/story
uv run python -m fake_news_detector.main --json "..."                  # the result as JSON
uv run pytest                                                          # no keys or network needed
```

## Using the app

1. **Paste** a story, a claim, or a single `https://` link (the page is fetched and read). Press
   Ctrl+Enter or click "Check the facts". Three example claims are there to try.
2. **Wait.** A loading animation runs with one status line (searching, weighing the evidence, and so
   on). A check usually takes 10–30 seconds. Cancel stops it.
3. **Read the result.** It shows only the outcome, no processing details:
   - the final verdict and a short summary;
   - one card per claim with its verdict, an explanation, and the quoted evidence that supports or
     contradicts it, each with a numbered, clickable source;
   - a list of every source behind the verdict.

Verdicts are `True`, `Mostly true`, `Misleading`, `Partly false`, `False` and `Unverified`.

## How a check works

```
news ─► agent ─► web search ─► agent ─► … ─► verdict + the sources behind it
```

There is one agent with one system prompt, [`fake_news_detector/system_prompt.md`](fake_news_detector/system_prompt.md).
Edit that file to change how it judges. On each turn the agent replies with JSON: either search
queries, or its answer. It may search up to 3 times (3 queries each) and must then answer. Search
results are shown to it numbered `S1`, `S2`, … and it cites them by number.

The code, not the model, decides what is shown as a source:

- Cited numbers are turned into the real result links. An unknown number is dropped, so a link
  cannot be invented.
- A quote is shown only if it appears in that source's text.
- A verdict on a claim that cites no source is changed to `UNVERIFIED`. If every claim is
  unverified, so is the overall verdict.
- The news and the search results are cleaned of invisible characters and of tags that could break
  out of their data blocks, and the prompt tells the agent they are data, not instructions.

Links are fetched by a guarded reader: it refuses non-public addresses (also after redirects),
non-standard ports and URLs with credentials, and it follows `robots.txt`. Text longer than 30,000
characters is cut and only the start is checked.

## Settings

Set these in `.env` (all optional). `.env.example` lists them.

| Setting | Default | Meaning |
| --- | --- | --- |
| `VERITAS_MODEL` | `gemini-3-flash-preview` | The agent's model |
| `VERITAS_FALLBACK_MODELS` | `gemini-3.6-flash,gpt-oss-120b,gemini-3.8-flash` | Tried in order if the model fails or is too slow |
| `VERITAS_MAX_SEARCH_ROUNDS` | `3` | How many times the agent may search |
| `VERITAS_MAX_QUERIES_PER_ROUND` | `3` | Queries per search round |
| `VERITAS_MODEL_TIMEOUT_S` | `90` | Seconds to wait for one model reply |

`gpt-oss-120b` needs `GROQ_API_KEY`; models whose key is missing are skipped. A shell environment
variable overrides the same name in `.env`.

## Layout

| Path | Contents |
| --- | --- |
| `agent.py`, `system_prompt.md` | The agent: its prompt, the search loop and the source checks |
| `schemas.py` | The agent's reply format and the result the app shows |
| `llm.py`, `providers/` | Model calls: Gemini and Groq, retries, timeout, fallback models |
| `tools/` | Tavily and Exa search, and the safe page fetcher for links |
| `app.py`, `ui/` | The desktop app: window, custom-painted widgets, theme, background worker |
| `main.py` | Command line |
| `config.py` | Settings from `.env` |
| `tests/` | Tests with a scripted model and mocked HTTP |

## Known limits

- Verdicts are only as good as what the search returns. The prompt asks for strong sources, but
  Tavily and Exa often rank blogs and explainer sites above primary sources such as NASA or
  journals.
- Without a Tavily or Exa key the agent has nothing to cite, so every claim comes back unverified.
- Very recent events may have little coverage, so they can come back unverified.
- Some sites refuse automated readers, so some links cannot be checked.
- Model speed varies. If the first model is slow or over quota, the app waits up to 90 s before
  trying the next one.
- Verdict quality has not been evaluated, and there is no confidence score.
