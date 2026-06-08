#!/usr/bin/env python3
"""
Learn your style from your edits.

Diffs the original snapshot against your edited file and infers an implicit
score per brief, appending the result to feedback.json. generate_content.py
reads that file back on the next run.

Scoring:
    deleted brief             -> 1 (clear reject)
    kept, untouched           -> 4 (implicit approval)
    light edit (sim > 0.6)    -> 3 (acceptable, room to improve)
    heavy edit (sim <= 0.6)   -> 2 (original was weak, rethink the angle)

Usage:
    python scripts/learn_from_edits.py output/2026-04-08_0900.md
"""

import os
import re
import sys
import json
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional, Dict, Tuple

ROOT = Path(__file__).resolve().parent.parent
FEEDBACK_FILE = ROOT / "feedback.json"


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.strip(), b.strip()).ratio()


def parse_md(path) -> Dict[str, dict]:
    """
    Parse an MD file of briefs. Returns {symbol: {"title": ..., "body": ...}}.
    Blocks without a ticker fall back to a positional key (legacy format).
    """
    text = open(path, encoding="utf-8").read()
    blocks = re.split(r'\n---\n', text)
    items = {}
    idx = 0
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        if block.startswith("#") and "<!-- TOPIC_START -->" not in block:
            continue
        ticker_m = re.search(r'\*\*Ticker:\*\*\s*(.+)$', block, re.MULTILINE)
        title_m = re.search(r'\*\*Title:\*\*\s*(.+)$', block, re.MULTILINE)
        body_m = re.search(r'\*\*Body:\*\*\s*([\s\S]+?)(?=\s*<!--\s*TOPIC_END|$)', block)
        if not ticker_m:
            ticker_m = re.search(r'<!--\s*TICKER:\s*(\S+?)(?:\s*\[.*?\])?\s*-->', block)
        if not title_m:
            title_m = re.search(r'^Title:\s*(.+)$', block, re.MULTILINE)
        if not body_m:
            body_m = re.search(r'^Body:\s*(.+)$', block, re.MULTILINE | re.DOTALL)
        key = ticker_m.group(1).strip() if ticker_m else f"__item_{idx}"
        if title_m and body_m:
            items[key] = {
                "title": title_m.group(1).strip(),
                "body": body_m.group(1).strip().replace("\n", " "),
            }
        idx += 1
    return items


def infer_score(original: dict, edited: Optional[dict]) -> Tuple[int, str]:
    """Infer an implicit score; returns (score, comment)."""
    if edited is None:
        return 1, "deleted by user"

    t_sim = similarity(original["title"], edited["title"])
    b_sim = similarity(original["body"], edited["body"])
    avg = (t_sim + b_sim) / 2

    if avg > 0.95:
        return 4, ""
    elif avg > 0.6:
        parts = []
        if t_sim < 0.95:
            parts.append(f"title edited (was: {original['title'][:30]}...)")
        if b_sim < 0.95:
            parts.append(f"body edited (similarity {b_sim:.0%})")
        return 3, "; ".join(parts)
    else:
        parts = []
        if t_sim < 0.6:
            parts.append(f"title rewritten (was: {original['title'][:30]}...)")
        if b_sim < 0.6:
            parts.append(f"body rewritten (similarity {b_sim:.0%})")
        return 2, "; ".join(parts)


def load_feedback() -> dict:
    if not FEEDBACK_FILE.exists():
        return {"sessions": []}
    with open(FEEDBACK_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_feedback(data: dict):
    with open(FEEDBACK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def maybe_print_summary(feedback: dict):
    """After 3+ sessions, print a learning summary."""
    sessions = feedback.get("sessions", [])
    if len(sessions) < 3:
        remaining = 3 - len(sessions)
        print(f"({len(sessions)} sessions logged; {remaining} more for a sharper summary)")
        return

    all_ratings = []
    for s in sessions:
        all_ratings.extend(s.get("ratings", []))

    high = [r for r in all_ratings if r.get("score", 0) >= 4]
    low = [r for r in all_ratings if r.get("score", 0) <= 2]
    print(f"\nLearned data so far: {len(all_ratings)} items "
          f"({len(high)} high, {len(low)} low)")

    if low:
        print("\nFrequently deleted/rewritten (low-score, last 5):")
        for r in low[-5:]:
            c = f"  -> {r['comment']}" if r.get("comment") else ""
            print(f"   [{r.get('symbol','')}] {r['title'][:40]}{c}")


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/learn_from_edits.py <output_md_path>")
        print("e.g.:  python scripts/learn_from_edits.py output/2026-04-08_0900.md")
        sys.exit(1)

    edited_path = sys.argv[1]
    original_path = edited_path.replace(".md", ".original.md")

    if not os.path.exists(original_path):
        print(f"No snapshot at {original_path}; using the edited file as baseline "
              f"(every item counts as kept)")
        original_path = edited_path

    print("Diffing:")
    print(f"  original: {original_path}")
    print(f"  edited:   {edited_path}")

    original_items = parse_md(original_path)
    edited_items = parse_md(edited_path)

    ratings = []
    score_dist = {1: 0, 2: 0, 3: 0, 4: 0}

    for symbol, orig in original_items.items():
        edited = edited_items.get(symbol)
        score, comment = infer_score(orig, edited)
        score_dist[score] += 1

        ratings.append({
            "symbol": symbol,
            "set": "A",
            "title": edited["title"] if edited else orig["title"],
            "body": edited["body"] if edited else orig["body"],
            "score": score,
            "comment": comment,
            "source": "implicit",
        })

        status = {1: "delete", 2: "rewrite", 3: "light-edit", 4: "kept"}.get(score, "?")
        print(f"  [{status}] [{symbol}] score {score}  {comment or ''}")

    print(f"\nTotals: kept {score_dist[4]} | light {score_dist[3]} | "
          f"rewrite {score_dist[2]} | delete {score_dist[1]}")

    feedback = load_feedback()
    session_label = "morning" if "0900" in edited_path or "AM" in edited_path else "evening"
    feedback["sessions"].append({
        "date": datetime.now().strftime("%Y-%m-%d"),
        "session": session_label,
        "source": "implicit_edit",
        "ratings": ratings,
    })
    save_feedback(feedback)
    print(f"\nWrote {len(ratings)} implicit ratings to feedback.json")
    print("  generate_content.py will read these on the next run")

    maybe_print_summary(feedback)

    # Clean up the consumed snapshot, but never the edited file itself.
    if original_path != edited_path and os.path.exists(original_path):
        os.remove(original_path)
        print(f"\nRemoved snapshot {os.path.basename(original_path)}")
    elif original_path == edited_path:
        print("\n(No snapshot file, nothing to clean up)")


if __name__ == "__main__":
    main()
