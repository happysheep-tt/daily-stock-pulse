#!/usr/bin/env python3
"""
Stock list parser
-----------------
Turns a raw "Top movers" dump (with rank, volume, percent change) into a clean
"Company Name TICKER" list, one per line. Handles both multi-line input and a
single pasted line where every row sits on the same line.

Usage:
    python scripts/parse_stocks.py                          # interactive paste
    python scripts/parse_stocks.py raw_movers.txt           # read from a file
    python scripts/parse_stocks.py raw_movers.txt -o stocks.txt   # custom output
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_stock_list(raw_text: str) -> list:
    """
    Extract "Company Name TICKER" entries from a raw movers dump.

    Multi-line example:
        1. Micron Technology MU 12,810   +5   +1764.63%
        2. Tesla Motors TSLA 9,707   -1   +597.34%

    Single-line example (everything on one line):
        1. Tesla Motors TSLA 92,865  0  +12.86% 2. Micron Technology MU 49,864 0 -7.39%

    The leading rank separator may be a Western dot or a CJK punctuation mark, so
    the pattern accepts a small set of separators for convenience.
    """
    pattern = r'\d+[.、。]\s*(.+?)\s+[\d,]+\s+[+\-]?\d+(?:\.\d+)?\s+[+\-][\d.]+%'
    return re.findall(pattern, raw_text)


def main():
    if len(sys.argv) > 1 and not sys.argv[1].startswith('-'):
        raw = Path(sys.argv[1]).read_text(encoding='utf-8')
    else:
        print("Paste the raw Top movers list. Finish with Enter then "
              "Ctrl+D (macOS/Linux) or Ctrl+Z (Windows):")
        print("-" * 60)
        lines = []
        try:
            while True:
                lines.append(input())
        except EOFError:
            pass
        raw = '\n'.join(lines)

    results = parse_stock_list(raw)
    output_text = '\n'.join(results)

    if '-o' in sys.argv:
        out_path = Path(sys.argv[sys.argv.index('-o') + 1])
    else:
        out_path = ROOT / "stocks.txt"

    out_path.write_text(output_text, encoding='utf-8')

    print(f"Parsed {len(results)} entries -> {out_path}")
    print("-" * 40)
    print(output_text)


if __name__ == "__main__":
    main()
