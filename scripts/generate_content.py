#!/usr/bin/env python3
"""
Content generator: turn the day's market data + news into one short,
social-media-style brief per symbol, blending in preferences learned from
your past edits.

Writes output/YYYY-MM-DD_HHMM.md plus a matching .original.md snapshot that
learn_from_edits.py later diffs against to learn your style.

Configuration (via .env or environment):
    ANTHROPIC_API_KEY    required
    ANTHROPIC_BASE_URL   optional, for gateways/proxies
    ANTHROPIC_MODEL      optional, comma-separated fallback chain
    OUTPUT_LANGUAGE      optional, default "English" (any language works)

Usage:
    python scripts/generate_content.py
"""

import sys
import os
import re
import time
from datetime import datetime
from pathlib import Path

from anthropic import Anthropic
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
load_dotenv(ROOT / ".env")

from fetch_news import build_news_context  # noqa: E402

OUTPUT_LANGUAGE = os.environ.get("OUTPUT_LANGUAGE", "English")
DEFAULT_MODELS = ["claude-opus-4-6", "claude-sonnet-4-6", "claude-haiku-4-5-20251001"]


def parse_stocks(stocks_text):
    result = []
    for line in stocks_text.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.rsplit(None, 1)
        if len(parts) == 2:
            name, symbol = parts
            result.append((symbol, name))
    return result


def get_client():
    """Build an Anthropic client from environment variables only."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY is not set. Add it to your .env file.")
        sys.exit(1)
    kwargs = {"api_key": api_key}
    base_url = os.environ.get("ANTHROPIC_BASE_URL", "").strip()
    if base_url:
        kwargs["base_url"] = base_url
    return Anthropic(**kwargs)


def get_models():
    raw = os.environ.get("ANTHROPIC_MODEL", "").strip()
    if raw:
        return [m.strip() for m in raw.split(",") if m.strip()]
    return DEFAULT_MODELS


def load_feedback_preferences(root: Path) -> str:
    """
    Read feedback.json, surface high/low-scoring examples, and build a style
    preferences block to inject into the prompt. Returns "" if there are fewer
    than 3 usable ratings.
    """
    import json
    feedback_file = root / "feedback.json"
    if not feedback_file.exists():
        return ""
    with open(feedback_file, encoding="utf-8") as f:
        data = json.load(f)

    all_ratings = []
    for session in data.get("sessions", []):
        all_ratings.extend(session.get("ratings", []))

    high = [r for r in all_ratings if r.get("score", 0) >= 4]
    low = [r for r in all_ratings if r.get("score", 0) <= 2]
    if len(high) + len(low) < 3:
        return ""

    lines = ["## Learned preferences from your past edits (follow these closely)"]

    comment_issues = []
    for r in all_ratings:
        comment = r.get("comment", "").strip()
        score = r.get("score", 0)
        if comment and score <= 3:
            comment_issues.append((r.get("symbol", ""), score, comment))

    if comment_issues:
        lines.append("\n### Specific problems flagged in past content (highest priority, must avoid):")
        for symbol, score, comment in comment_issues[-15:]:
            lines.append(f"- [{symbol} score {score}] {comment}")

    if high:
        lines.append("\n### High-scoring examples (>=4), learn from this style:")
        for r in high[-6:]:
            c = f"  note: {r['comment']}" if r.get("comment") else ""
            lines.append(f"- [score {r['score']}] {r['title']}{c}")
            lines.append(f"  {r['body'][:120]}")
    if low:
        lines.append("\n### Low-scoring examples (<=2), avoid entirely:")
        for r in low[-5:]:
            c = f"  note: {r['comment']}" if r.get("comment") else ""
            lines.append(f"- [score {r['score']}] {r['title']}{c}")

    return "\n".join(lines)


def call_api(client, models, prompt, label, max_tokens=8192):
    """Generic API call with model-fallback retry. Raises if all models fail."""
    RETRY = 3
    WAIT = 5
    for model in models:
        for attempt in range(1, RETRY + 1):
            try:
                print(f"  [{label}] model={model} attempt {attempt}...")
                msg = client.messages.create(
                    model=model,
                    max_tokens=max_tokens,
                    messages=[{"role": "user", "content": prompt}],
                )
                text = msg.content[0].text
                print(f"  [{label}] ok (model={model})")
                return text
            except Exception as e:
                print(f"  [{label}] failed: {e}")
                if attempt < RETRY:
                    print(f"    -> retrying in {WAIT}s...")
                    time.sleep(WAIT)
        print(f"  [{label}] {model} exhausted, trying next model...")
    raise RuntimeError(f"[{label}] all models failed; check your API configuration")


def parse_api_response(text):
    """
    Parse the === SYMBOL === / Title: / Body: format the model returns.
    Returns [{"ticker": ..., "title": ..., "body": ...}, ...].
    """
    parts = re.split(r'(?m)^===\s*(.+?)\s*===\s*$', text)
    items = []
    for i in range(1, len(parts), 2):
        symbol = parts[i].strip()
        content = parts[i + 1] if i + 1 < len(parts) else ""
        title_m = re.search(r'^Title:\s*(.+)$', content, re.MULTILINE)
        body_m = re.search(r'^Body:\s*([\s\S]+?)(?=\n===|$)', content)
        title = title_m.group(1).strip() if title_m else ""
        body = body_m.group(1).strip() if body_m else ""
        if title or body:
            items.append({"ticker": symbol, "title": title, "body": body})
    return items


def format_md(items, timestamp, session_label):
    """
    Format parsed items into the MD layout that learn_from_edits / generate_review
    can parse. Blocks separated by ---, ticker marked with **Ticker:**.
    """
    header = f"# {timestamp} {session_label}\n\n"
    sections = []
    for item in items:
        section = (f"**Ticker:** {item['ticker']}\n"
                   f"Title: {item['title']}\nBody: {item['body']}")
        sections.append(section)
    return header + "\n\n---\n\n".join(sections) + "\n"


def build_rules(lang: str) -> str:
    """Generation rules. Language-agnostic: all output goes in `lang`."""
    return f"""## Output language
- Write every Title and Body in {lang}.

## Title rules
- Keep it tight and punchy; aim for a short, scroll-stopping line.
- The title MUST end with a question mark. Only exception: a move of >=10% may
  end with an exclamation mark, or an exclamation + question combo.
- Percent moves in the title may be rounded to whole numbers (10.98% -> 11%).
  NEVER put an exact share price in the title.
- Only show a percent number in the title when the move is >=5%. For broad-market
  tickers (SPY/.SPX/QQQ/.IXIC), use a thematic line with no number.
- Pick whichever of these title styles fits best:
  1. Thematic question, no number: "Megacap rally stalls — can the bid hold into Q2?"
  2. Ticker + move: "RKLB rips 12% as the space trade reawakens — chase or wait?"
  3. Catalyst-led: "SOXL surges 18% — how long can the chip rally last?"
- Avoid flat phrasing like "closed at" or "now trading at".
- Do not lean on the same shock words ("meltdown", "carnage", "implodes") repeatedly.
- If the symbol reports earnings today or tomorrow, the title MUST signal it
  ("earnings", "results", "guidance").
- If the symbol IPO'd within the last 7 days, the title MUST signal it
  ("IPO", "debut", "first day").

## Body rules
- 2-3 sentences. Keep it lean; do not pad with filler or repetition.
- The first sentence states the percent move and the key level, taken straight
  from the market data. Do NOT cite volume or intraday range unless that figure
  is itself the news (e.g. "volume hit a record").
- The driver of the move MUST come from the recent news. If the news gives a
  clear cause (a debt raise, a regulatory event, an IPO), use it; do not invent.
- Attribution timing: only blame a drop on "earnings miss" / "cut guidance" if
  the recent news has a clear earnings/guidance event dated within the last 3
  trading days. If the report is older than that, find a fresher catalyst.
- If a company trades as both an HK and a US line, the two briefs must take
  clearly different angles — no near-duplicates.
- End with one short, conversational hook question. Avoid editorial filler like
  "worth watching" or "remains to be seen"."""


def main():
    market_data = (ROOT / "market_data.txt").read_text(encoding="utf-8")
    stocks_text = (ROOT / "stocks.txt").read_text(encoding="utf-8")

    stocks_list = parse_stocks(stocks_text)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    preferences = load_feedback_preferences(ROOT)
    if preferences:
        print("Loaded learned preferences from past edits")
    else:
        print("(No edit-history data yet)")

    print("Fetching the last 7 days of news...")
    news_context = build_news_context(stocks_list, days=7)
    print("News ready\n")

    session_label = "AM"
    client = get_client()
    models = get_models()
    stock_count = len(stocks_list)
    rules = build_rules(OUTPUT_LANGUAGE)

    prompt = f"""You are an expert financial-content writer. For each symbol below,
write one news-driven, social-media-style brief.

Current time: {timestamp} ({session_label} update).

## Realtime market data (all price numbers MUST come from here)
{market_data}

## News from the last 7 days (use it to explain the move)
{news_context}
{preferences}

## Symbol list
{stocks_text}

{rules}

## Output format (strict)
=== SYMBOL ===
Title: ...
Body: ...

Output all {stock_count} symbols in order; do not skip any."""

    raw = call_api(client, models, prompt, "generate", max_tokens=8192)

    items = parse_api_response(raw)
    if not items:
        print("Could not parse any content from the API response. Raw output:")
        print(raw[:500])
        sys.exit(1)

    md_content = format_md(items, timestamp, session_label)

    today = datetime.now().strftime("%Y-%m-%d")
    suffix = datetime.now().strftime("%H%M")
    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)

    out_file = out_dir / f"{today}_{suffix}.md"
    original_file = out_dir / f"{today}_{suffix}.original.md"

    out_file.write_text(md_content, encoding="utf-8")
    original_file.write_text(md_content, encoding="utf-8")

    print(f"\nGenerated {len(items)} briefs")
    print(f"  editable: {out_file}")
    print(f"  snapshot: {original_file}")
    print("\nNext steps:")
    print(f"  1. Review/edit {out_file.name}")
    print(f"  2. python scripts/generate_review.py {out_file}")
    print(f"  3. python scripts/learn_from_edits.py {out_file}")


if __name__ == "__main__":
    main()
