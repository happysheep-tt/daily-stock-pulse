#!/usr/bin/env python3
"""
Real-time market data fetcher.

Three-tier quote source, each tier only filling in what the previous one missed:

    1. Tiger MCP        -- drive the `tigermcp` MCP server through the Claude CLI
                           (best realtime coverage; optional, skipped if no CLI)
    2. Tiger OpenAPI    -- direct `tigeropen` SDK calls, incl. overnight quotes
                           (optional, needs a Tiger OpenAPI config file)
    3. yfinance         -- free fallback, always available, no credentials

The tool works out of the box with only yfinance. Plug in Tiger Brokers OpenAPI
or the Tiger MCP server for higher-quality realtime and overnight pricing.

Usage:
    python scripts/fetch_data.py [stocks_file]   # stocks_file defaults to stocks.txt
"""

import os
import sys
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import yfinance as yf
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Overnight quotes only fire above this absolute percent move.
OVERNIGHT_THRESHOLD_PCT = float(os.environ.get("OVERNIGHT_THRESHOLD_PCT", "3.0"))

# ── Tiger symbol mapping (Tiger and yfinance name things differently) ──────────
# Tiger indices have no ^ prefix, HK tickers are zero-padded to 5 digits with no
# .HK suffix, and futures follow their own convention.
TIGER_ALIAS = {
    ".SPX":   "SPX",      # S&P 500
    ".IXIC":  "IXIC",     # NASDAQ Composite
    ".DJI":   "DJI",      # Dow Jones
    "HSI":    "HSI",      # Hang Seng Index
    "CLmain": "CL",       # Crude oil futures (front month)
    "BTC-USD": "BTCUSD",  # Bitcoin
    "ETH-USD": "ETHUSD",  # Ethereum
}

# ── yfinance fallback symbol mapping ───────────────────────────────────────────
YF_ALIAS = {
    ".SPX":   "^GSPC",
    ".IXIC":  "^IXIC",
    ".DJI":   "^DJI",
    "HSI":    "^HSI",
    "CLmain": "CL=F",
    "BTC-USD": "BTC-USD",
    "ETH-USD": "ETH-USD",
}


def tiger_symbol(symbol: str) -> str:
    """Translate a stocks.txt symbol into a Tiger-recognizable symbol."""
    if symbol in TIGER_ALIAS:
        return TIGER_ALIAS[symbol]
    # Pure digits are treated as HK tickers: Tiger zero-pads to 5 digits (no .HK).
    if symbol.isdigit():
        return f"{int(symbol):05d}"
    return symbol


def yf_symbol(symbol: str) -> str:
    """Translate a stocks.txt symbol into a yfinance-recognizable symbol."""
    if symbol in YF_ALIAS:
        return YF_ALIAS[symbol]
    if symbol.isdigit():
        return f"{int(symbol):04d}.HK"
    return symbol


def format_price(price: float) -> str:
    if price >= 10000:
        return f"${price:,.0f}"
    elif price >= 1000:
        return f"${price:,.2f}"
    else:
        return f"${price:.2f}"


def fetch_via_tiger_mcp(symbols_map: dict):
    """
    Pull realtime quotes by driving the `tigermcp` MCP server through the Claude CLI.

    symbols_map: { tiger_sym: original_sym }
    Returns ({ original_sym: (price, prev_close, change, pct) }, failed_originals).
    """
    if not shutil.which("claude"):
        print("  [Tiger-MCP] claude CLI not found, skipping")
        return {}, list(symbols_map.values())

    tiger_syms = list(symbols_map.keys())
    prompt = f"""Use the Tiger MCP realtime quote tool to fetch quotes for these symbols: {", ".join(tiger_syms)}.

Return JSON only in this exact shape:
{{
  "quotes": [
    {{"symbol": "NVDA", "latest_price": 0, "pre_close": 0}}
  ]
}}

Rules:
- Use the MCP tool, do not estimate.
- Include every symbol that the tool returns.
- If a symbol is unavailable, omit it from quotes.
- Output raw JSON only, no markdown fences.
"""

    cmd = [
        "claude",
        "--print",
        "--allowedTools",
        "mcp__tigermcp__get_realtime_quote",
        "--disallowedTools",
        "Bash,Edit,Write,Read,WebSearch,WebFetch",
    ]

    try:
        result = subprocess.run(
            cmd, input=prompt, capture_output=True, text=True, check=True, timeout=120,
        )
    except Exception as e:
        stderr = ""
        if isinstance(e, subprocess.CalledProcessError):
            stderr = (e.stderr or "").strip()
        if stderr:
            print(f"  [Tiger-MCP] call failed: {e}\n  [Tiger-MCP] stderr: {stderr}")
        else:
            print(f"  [Tiger-MCP] call failed: {e}")
        return {}, list(symbols_map.values())

    raw = result.stdout.strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start == -1 or end == -1 or end <= start:
            print("  [Tiger-MCP] response was not valid JSON, skipping")
            return {}, list(symbols_map.values())
        try:
            data = json.loads(raw[start:end + 1])
        except json.JSONDecodeError as e:
            print(f"  [Tiger-MCP] JSON parse failed: {e}")
            return {}, list(symbols_map.values())

    quotes = data.get("quotes", [])
    results = {}
    failed_originals = []

    for item in quotes:
        tsym = str(item.get("symbol", "")).strip()
        orig = symbols_map.get(tsym)
        if not orig:
            continue
        try:
            price = float(item.get("latest_price"))
            prev = float(item.get("pre_close"))
            if price <= 0 or prev <= 0:
                raise ValueError("invalid price")
            change = price - prev
            pct = (change / prev) * 100
            results[orig] = (price, prev, change, pct)
        except Exception as e:
            print(f"  [Tiger-MCP] {orig} parse failed: {e}")
            failed_originals.append(orig)

    returned_originals = set(results.keys())
    for orig in symbols_map.values():
        if orig not in returned_originals and orig not in failed_originals:
            failed_originals.append(orig)

    if results:
        print(f"  [Tiger-MCP] returned {len(results)} symbols")

    return results, failed_originals


def fetch_via_tiger(symbols_map: dict, client_config):
    """
    Batch-fetch regular-session quotes with the Tiger QuoteClient.

    symbols_map: { tiger_sym: original_sym }
    Returns ({ original_sym: (price, prev_close, change, pct) }, failed_originals).
    """
    from tigeropen.quote.quote_client import QuoteClient
    try:
        client = QuoteClient(client_config)
    except Exception as e:
        print(f"  [Tiger] client init failed: {e}, falling back to yfinance")
        return {}, list(symbols_map.values())

    tiger_syms = list(symbols_map.keys())
    try:
        df = client.get_stock_briefs(tiger_syms)
    except Exception as e:
        print(f"  [Tiger] batch request failed: {e}, falling back to yfinance")
        return {}, list(symbols_map.values())

    results = {}
    failed_originals = []
    for _, row in df.iterrows():
        tsym = row["symbol"]
        orig = symbols_map.get(tsym)
        if orig is None:
            continue
        price = row.get("latest_price")
        prev = row.get("pre_close")
        if price is None or prev is None or prev == 0:
            failed_originals.append(orig)
            continue
        try:
            price = float(price)
            prev = float(prev)
            if price <= 0 or prev <= 0:
                raise ValueError("invalid price")
            change = price - prev
            pct = (change / prev) * 100
            results[orig] = (price, prev, change, pct)
        except Exception as e:
            print(f"  [Tiger] {orig} parse failed: {e}")
            failed_originals.append(orig)

    returned_originals = set(results.keys())
    for orig in symbols_map.values():
        if orig not in returned_originals and orig not in failed_originals:
            failed_originals.append(orig)

    return results, failed_originals


def fetch_overnight_via_tiger(tiger_symbols: list, symbols_map: dict, client_config):
    """
    Batch-fetch overnight-session quotes with get_quote_overnight.

    tiger_symbols: Tiger-format symbols (US equities only; indices/HK excluded).
    symbols_map:   { tiger_sym: original_sym }
    Returns { original_sym: (overnight_price, regular_close, change, pct) } for
    moves at or above OVERNIGHT_THRESHOLD_PCT only.
    """
    from tigeropen.quote.quote_client import QuoteClient
    try:
        client = QuoteClient(client_config)
    except Exception as e:
        print(f"  [Tiger-overnight] client init failed: {e}")
        return {}

    # Overnight endpoint supports US equities only (no indices, no HK).
    us_syms = [s for s in tiger_symbols
               if not s.isdigit() and s not in ("SPX", "IXIC", "DJI", "HSI")]
    if not us_syms:
        return {}

    try:
        df = client.get_quote_overnight(us_syms)
    except Exception as e:
        print(f"  [Tiger-overnight] batch request failed: {e}")
        return {}

    results = {}
    for _, row in df.iterrows():
        tsym = row.get("symbol")
        orig = symbols_map.get(tsym)
        if orig is None:
            continue
        try:
            price = float(row.get("latest_price") or 0)
            reg_close = float(row.get("pre_close") or 0)  # regular-session close
            if price <= 0 or reg_close <= 0:
                continue
            change = price - reg_close
            pct = (change / reg_close) * 100
            if abs(pct) >= OVERNIGHT_THRESHOLD_PCT:   # significant moves only
                results[orig] = (price, reg_close, change, pct)
        except Exception:
            continue

    return results


def fetch_via_yfinance(symbol: str):
    """Single-symbol yfinance fallback; returns (price, prev, change, pct)."""
    fetch_sym = yf_symbol(symbol)
    hist = yf.Ticker(fetch_sym).history(period="5d")
    if len(hist) < 2:
        raise ValueError("fewer than 2 history rows")
    price = float(hist["Close"].iloc[-1])
    prev = float(hist["Close"].iloc[-2])
    change = price - prev
    pct = (change / prev) * 100
    return price, prev, change, pct


# ── Main flow ──────────────────────────────────────────────────────────────────

def main():
    stocks_filename = sys.argv[1] if len(sys.argv) > 1 else "stocks.txt"
    stocks_path = ROOT / stocks_filename
    print(f"Reading symbol list: {stocks_filename}")

    tickers = []
    with open(stocks_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.rsplit(None, 1)
            if len(parts) == 2:
                name, symbol = parts
                tickers.append((symbol, name))

    print(f"Fetching realtime data ({len(tickers)} symbols)...")

    # Collect everything, then write the file in the original stocks.txt order.
    all_results = {}       # { symbol: (price, prev, change, pct, source_tag) }
    overnight_results = {}  # { symbol: (on_price, reg_close, on_change, on_pct) }
    error_msgs = {}        # { symbol: error_message }

    # ── Tier 1: Tiger MCP ──────────────────────────────────────────────────────
    tiger_mcp_failed_symbols = [sym for sym, _ in tickers]
    use_tiger_mcp = os.environ.get("USE_TIGER_MCP", "1") != "0"
    symbols_map = {tiger_symbol(sym): sym for sym, _ in tickers}

    if use_tiger_mcp:
        tiger_mcp_results, tiger_mcp_failed_symbols = fetch_via_tiger_mcp(symbols_map)
        for orig_sym, data in tiger_mcp_results.items():
            price, prev, change, pct = data
            all_results[orig_sym] = (price, prev, change, pct, "Tiger-MCP")
    else:
        print("  [Tiger-MCP] disabled (USE_TIGER_MCP=0)")

    # ── Tier 2: Tiger OpenAPI (only for what MCP missed) ───────────────────────
    tiger_ok = False
    client_config = None
    tiger_failed_symbols = list(tiger_mcp_failed_symbols)

    tiger_config_path = os.environ.get("TIGER_CONFIG_PATH", "")
    if tiger_config_path:
        try:
            from tigeropen.tiger_open_config import TigerOpenClientConfig
            client_config = TigerOpenClientConfig(props_path=tiger_config_path)
            tiger_ok = True
            print(f"  [Tiger] loaded config: {tiger_config_path}")
        except Exception as e:
            print(f"  [Tiger] config load failed, falling back to yfinance: {e}")
    else:
        print("  [Tiger] TIGER_CONFIG_PATH not set, skipping Tiger OpenAPI")

    if tiger_ok and client_config and tiger_failed_symbols:
        fallback_symbols_map = {
            tiger_symbol(sym): sym for sym, _ in tickers if sym in tiger_failed_symbols
        }
        tiger_results, tiger_failed_symbols = fetch_via_tiger(
            fallback_symbols_map, client_config
        )
        for orig_sym, data in tiger_results.items():
            price, prev, change, pct = data
            all_results[orig_sym] = (price, prev, change, pct, "Tiger")

        # Overnight quotes (get_quote_overnight)
        tiger_syms_fetched = [
            tiger_symbol(sym) for sym, _ in tickers if sym in tiger_results
        ]
        overnight_results = fetch_overnight_via_tiger(
            tiger_syms_fetched, fallback_symbols_map, client_config)
        if overnight_results:
            print(f"  [Tiger-overnight] significant overnight moves: "
                  f"{list(overnight_results.keys())}")

    # ── Tier 3: yfinance fallback (only for symbols Tiger could not resolve) ───
    for symbol, name in tickers:
        if symbol not in tiger_failed_symbols:
            continue
        try:
            price, prev, change, pct = fetch_via_yfinance(symbol)
            all_results[symbol] = (price, prev, change, pct, "yfinance-fallback")
        except Exception as e:
            error_msgs[symbol] = str(e)

    # ── Write market_data.txt in the original stocks.txt order ─────────────────
    lines = [
        "# Realtime market data",
        f"# Fetched at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "# These are real realtime prices. Generated content must use these numbers.\n",
    ]

    print("\n--- Writing in stocks.txt order ---")
    for symbol, name in tickers:
        if symbol in all_results:
            price, prev, change, pct, src = all_results[symbol]
            price_str = format_price(price)
            line = f"{name} ({symbol}): price {price_str}  change {change:+.2f} ({pct:+.2f}%)"
            if symbol in overnight_results:
                on_price, reg_close, on_change, on_pct = overnight_results[symbol]
                line += f"  [overnight: {format_price(on_price)} ({on_pct:+.2f}%)]"
            lines.append(line)
            print(f"  ok [{src}] {line}")
        else:
            err = error_msgs.get(symbol, "unknown error")
            line = f"{name} ({symbol}): data unavailable ({err})"
            lines.append(line)
            print(f"  -- {line}")

    (ROOT / "market_data.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\nMarket data saved to market_data.txt")


if __name__ == "__main__":
    main()
