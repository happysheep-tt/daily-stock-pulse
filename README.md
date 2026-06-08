# Daily Stock Pulse

**An automated pipeline that turns the day's biggest US stock movers into short,
social-media-ready briefs — one scroll-stopping post per ticker, grounded in
real prices and real news.**

Point it at a list of the day's top movers and it will: pull live quotes, pull
the last week of headlines, and draft a punchy, question-led blurb for each name
in the voice of a sharp markets account. You review and tweak; it learns from
your edits and writes more like you next time.

```
raw movers ──▶ parse ──▶ fetch prices ──▶ fetch news ──▶ generate briefs ──▶ review & copy
                                                              ▲                      │
                                                              └──── learn from your edits
```

> Built to run hands-off every morning, but every step is a standalone script
> you can run on its own.

---

## Why it's useful

- **Grounded, not hallucinated.** Every price and percent comes from a live quote
  file; every catalyst traces back to a real headline. The prompt forbids
  inventing events or pulling prices from model memory.
- **Opinionated social voice.** Short titles that end on a question, a tight
  3-sentence body, a hook the reader can actually answer — tuned to stop the
  scroll, not to read like a press release.
- **Learns your style.** Edit the drafts however you like; `learn_from_edits.py`
  diffs your edits against the original and feeds the lesson back into the next
  run. Delete a brief and it learns that angle doesn't land.
- **Language-agnostic.** Output English by default, or set `OUTPUT_LANGUAGE` to
  anything else — the editorial rules are language-neutral.
- **Runs free out of the box.** Works on yfinance + Yahoo RSS with no paid data
  feed. Plug in [Finnhub](https://finnhub.io/) for richer news and
  [Tiger Brokers OpenAPI](https://www.itigerup.com/openapi) for higher-quality
  realtime and overnight quotes.

## Pipeline

| Step | Script | Reads | Writes |
|------|--------|-------|--------|
| 1 | `parse_stocks.py` | raw movers dump | `stocks.txt` |
| 2 | `fetch_data.py` | `stocks.txt` | `market_data.txt` |
| 3 | `fetch_news.py` | `stocks.txt` | `news_data.txt` |
| 4 | `generate_content.py` | the three files above + `feedback.json` | `output/<date>.md` (+ snapshot) |
| 5 | `generate_review.py` | `output/<date>.md` | a copy-helper HTML page |
| 6 | `learn_from_edits.py` | your edited `.md` vs. its snapshot | `feedback.json` |

### Market data: three tiers, graceful fallback

`fetch_data.py` fills each symbol from the best source available, then falls back:

1. **Tiger MCP** — drives the `tigermcp` MCP server through the Claude CLI for
   realtime quotes. Optional; skipped automatically if the CLI isn't present.
2. **Tiger OpenAPI** — direct `tigeropen` SDK calls, including overnight-session
   pricing (handy when US markets are closed in your timezone). Optional; needs a
   Tiger OpenAPI config file.
3. **yfinance** — free, always-on fallback. No credentials, no setup.

With nothing configured you still get a full run on yfinance data.

## Quick start

```bash
git clone https://github.com/happysheep-tt/daily-stock-pulse.git
cd daily-stock-pulse

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env        # then add at least ANTHROPIC_API_KEY
```

Try it on the bundled example:

```bash
python scripts/parse_stocks.py examples/raw_movers.example.txt -o stocks.txt
python scripts/fetch_data.py          # live quotes for the 8 example tickers
python scripts/fetch_news.py          # last 7 days of headlines
python scripts/generate_content.py    # draft the briefs -> output/
```

Then review and publish:

```bash
# edit the new file in output/ (delete weak briefs, tweak titles)
python scripts/generate_review.py output/<file>.md   # build the copy-helper page
python scripts/learn_from_edits.py output/<file>.md  # teach it from your edits
```

Or run the whole thing at once:

```bash
./run.sh examples/raw_movers.example.txt
```

## Configuration

All config lives in `.env` (see [`.env.example`](.env.example)). The essentials:

| Variable | Required | Purpose |
|----------|----------|---------|
| `ANTHROPIC_API_KEY` | **yes** | Drafting the briefs |
| `OUTPUT_LANGUAGE` | no | Output language, default `English` |
| `FINNHUB_API_KEY` | recommended | Company news; falls back to Yahoo RSS without it |
| `TIGER_CONFIG_PATH` | no | Enables Tiger OpenAPI realtime + overnight quotes |
| `USE_TIGER_MCP` | no | `0` to disable the Tiger MCP tier |
| `GITHUB_TOKEN` / `GITHUB_OWNER` / `GITHUB_REPO` | no | Publish the review page to GitHub Pages |

The editorial voice and skip rules live in [`prompt.md`](prompt.md) — edit that
file to change how the briefs read.

## Output format

`generate_content.py` writes one block per ticker. The format is intentionally
plain so the downstream scripts can parse it and so you can edit it by hand:

```
**Ticker:** NVDA
Title: NVDA pops 4% to a fresh high — is the AI compute trade reaccelerating?
Body: NVIDIA rose 4% to a record after a major cloud customer lifted its 2026
capex guide. Sell-side targets cluster in the $180-200 zone... add into
strength or wait for the pullback?
```

See [`examples/sample_output.md`](examples/sample_output.md) for a full sample.

## The feedback loop

This is the part that makes it feel personal over time:

1. `generate_content.py` saves an `.original.md` snapshot next to each draft.
2. You edit the draft — rewrite titles, trim bodies, **delete** briefs you'd
   never post.
3. `learn_from_edits.py` diffs edited vs. original and assigns each brief an
   implicit score (deleted = reject, kept = approved, lightly/heavily edited in
   between), appended to `feedback.json`.
4. The next run feeds your highest- and lowest-scoring examples back into the
   prompt, so it drifts toward what you actually publish.

## Automating it

Schedule `run.sh` with cron (or any scheduler) to draft every morning:

```cron
# 7:30am on weekdays
30 7 * * 1-5  cd /path/to/daily-stock-pulse && ./run.sh >> output/run.log 2>&1
```

## A note on data sources

This tool reads market data and news through public APIs (yfinance, Yahoo
Finance RSS, Finnhub) and, optionally, the Tiger Brokers OpenAPI / Tiger MCP
server for realtime and overnight quotes. It does not place trades or touch any
brokerage account. You bring your own API keys.

## Disclaimer

For research and content-production purposes only. Nothing this tool generates
is financial advice. Always verify numbers before publishing.

## License

[MIT](LICENSE)
