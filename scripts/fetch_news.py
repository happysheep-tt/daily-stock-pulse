#!/usr/bin/env python3
"""
News fetcher: pull the last ~7 days of headlines for every symbol in stocks.txt
and write them to news_data.txt for the content generator to reference.

Primary source: Finnhub /company-news (equities)
Fallback:       Yahoo Finance RSS (indices, crypto, commodities, thin HK coverage)

Usage:
    python scripts/fetch_news.py              # reads stocks.txt
    python scripts/fetch_news.py stocks.txt   # explicit path
"""

import sys
import os
from datetime import datetime, timedelta
from pathlib import Path

import requests
import feedparser
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

FINNHUB_API_KEY = os.environ.get("FINNHUB_API_KEY", "")
FINNHUB_BASE = "https://finnhub.io/api/v1/company-news"

# ── Symbols routed through Yahoo Finance RSS (indices, crypto, commodities) ────
# key = stocks.txt symbol, value = Yahoo RSS `s=` parameter
YAHOO_RSS_SYMBOLS = {
    ".SPX":    "%5EGSPC",
    ".IXIC":   "%5EIXIC",
    ".DJI":    "%5EDJI",
    "HSI":     "%5EHSI",
    "CLmain":  "CL%3DF",    # CL=F
    "BTC-USD": "BTC-USD",
    "ETH-USD": "ETH-USD",
    "USO":     "USO",
    "GLD":     "GLD",
    "SLV":     "SLV",
    "UNG":     "UNG",
}

# ── Related-symbol fallback: borrow headlines from peers when a symbol is dry ──
RELEVANCE_MAP = {
    "CRWV":   ["NVDA", "NBIS", "AMD"],
    "CRCL":   ["COIN", "MSTR"],
    "NBIS":   ["NVDA", "AMD"],
    "SOXL":   ["NVDA", "AMD", "MU", "INTC"],
    "D05.SI": ["JPM", "BAC"],
    "NIO":    ["TSLA", "LI", "XPEV"],
    "USO":    ["XOM", "CVX"],
    ".SPX":   ["SPY"],
    ".IXIC":  ["QQQ"],
    "SNDK":   ["WDC", "STX", "MU"],
    "PLTR":   ["AI", "MSFT"],
}


# ── Finnhub ────────────────────────────────────────────────────────────────────

def fetch_finnhub(symbol: str, days: int = 7):
    """Fetch the last `days` of headlines from Finnhub /company-news."""
    if not FINNHUB_API_KEY:
        return []
    date_to = datetime.now().strftime("%Y-%m-%d")
    date_from = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    try:
        resp = requests.get(
            FINNHUB_BASE,
            params={
                "symbol": symbol,
                "from": date_from,
                "to": date_to,
                "token": FINNHUB_API_KEY,
            },
            timeout=10,
        )
        resp.raise_for_status()
        items = resp.json()
        if not isinstance(items, list):
            return []
        result = []
        for item in items[:6]:
            ts = item.get("datetime", 0)
            title = item.get("headline", "").strip()
            pub = item.get("source", "")
            if ts and title:
                date_str = datetime.fromtimestamp(ts).strftime("%m-%d")
                result.append({"title": title, "publisher": pub, "date": date_str})
        return result
    except Exception:
        return []


# ── Yahoo Finance RSS (via feedparser, more reliable) ──────────────────────────

def _yahoo_sym_for(symbol: str) -> str:
    """Translate a stocks.txt symbol into a Yahoo RSS `s=` parameter."""
    if symbol in YAHOO_RSS_SYMBOLS:
        return YAHOO_RSS_SYMBOLS[symbol]
    # HK tickers (pure digits): zero-pad to 4 digits + .HK
    if symbol.isdigit():
        return f"{int(symbol):04d}.HK"
    return symbol


def fetch_yahoo_rss(symbol: str, days: int = 7):
    """Fetch headlines from Yahoo Finance RSS (indices/crypto/commodities/HK)."""
    rss_sym = _yahoo_sym_for(symbol)
    url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={rss_sym}&region=US&lang=en-US"
    cutoff = datetime.now() - timedelta(days=days)
    try:
        feed = feedparser.parse(url)
        result = []
        for entry in feed.entries[:10]:
            title = (entry.get("title") or "").strip()
            if not title:
                continue
            pub_struct = entry.get("published_parsed") or entry.get("updated_parsed")
            if pub_struct:
                pub_dt = datetime(*pub_struct[:6])
                if pub_dt < cutoff:
                    continue
                date_str = pub_dt.strftime("%m-%d")
            else:
                date_str = ""
            source = entry.get("source", {}).get("title") if isinstance(entry.get("source"), dict) else "Yahoo Finance"
            if not source:
                source = "Yahoo Finance"
            result.append({"title": title, "publisher": source, "date": date_str})
            if len(result) >= 6:
                break
        return result
    except Exception:
        return []


# ── Unified entry point ─────────────────────────────────────────────────────────

def fetch_news(symbol: str, days: int = 7):
    """
    Fetch news for a single symbol.
    Returns (items, source) where source is "finnhub" / "yahoo_rss" / "fallback:{fb}".
    """
    if symbol in YAHOO_RSS_SYMBOLS:
        return fetch_yahoo_rss(symbol, days), "yahoo_rss"

    # HK tickers (pure digits): Yahoo RSS (Finnhub HK coverage is unreliable).
    if symbol.isdigit():
        return fetch_yahoo_rss(symbol, days), "yahoo_rss"

    items = fetch_finnhub(symbol, days)
    if items:
        return items, "finnhub"
    return [], "finnhub"


def parse_stocks(stocks_file):
    result = []
    with open(stocks_file, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.rsplit(None, 1)
            if len(parts) == 2:
                name, symbol = parts
                result.append((symbol, name))
    return result


def build_news_context(stocks_list, days: int = 7) -> str:
    sections = []
    for symbol, name in stocks_list:
        items, source = fetch_news(symbol, days)
        source_note = ""

        if not items:
            for fb in RELEVANCE_MAP.get(symbol, []):
                fb_items, fb_src = fetch_news(fb, days)
                if fb_items:
                    items = fb_items
                    source_note = f" (no direct news; headlines below are from related symbol {fb})"
                    source = f"fallback:{fb}"
                    break

        lines = [f"### {name} ({symbol}){source_note}"]
        if items:
            for item in items[:4]:
                date_part = f"[{item['date']}] " if item["date"] else ""
                lines.append(f"- {date_part}{item['title']}  -- {item['publisher']}")
        else:
            lines.append("- No headlines in the last 7 days; infer the driver from "
                         "sector context and the day's percent move.")
        sections.append("\n".join(lines))
    return "\n\n".join(sections)


def main():
    if not FINNHUB_API_KEY:
        print("Note: FINNHUB_API_KEY not set, Finnhub is skipped (Yahoo RSS only)")

    stocks_file = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "stocks.txt")
    if not os.path.exists(stocks_file):
        print(f"Could not find {stocks_file}")
        sys.exit(1)

    stocks = parse_stocks(stocks_file)
    print(f"Fetching news ({len(stocks)} symbols)...")

    for symbol, name in stocks:
        items, source = fetch_news(symbol)
        if items:
            print(f"  ok [{source}] {symbol}: {len(items)} headlines")
        else:
            found_fb = False
            for fb in RELEVANCE_MAP.get(symbol, []):
                fb_items, fb_src = fetch_news(fb)
                if fb_items:
                    print(f"  ~ {symbol}: no direct news, related {fb} ({fb_src}) "
                          f"has {len(fb_items)}")
                    found_fb = True
                    break
            if not found_fb:
                print(f"  -- {symbol}: no news")

    news_context = build_news_context(stocks)
    header = (f"# News digest (last 7 days)\n"
              f"# Fetched at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")

    (ROOT / "news_data.txt").write_text(header + news_context, encoding="utf-8")
    print("\nNews data saved to news_data.txt")


if __name__ == "__main__":
    main()
