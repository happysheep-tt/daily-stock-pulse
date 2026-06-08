#!/usr/bin/env python3
"""
Review page generator.

Turns an output/*.md file into a single-page HTML "copy helper": one card per
brief, with copy-to-clipboard buttons and keyboard navigation, so you can paste
each post into your scheduler or social tool one tap at a time.

Optionally publishes the page to GitHub Pages (set GITHUB_TOKEN / GITHUB_OWNER /
GITHUB_REPO) so teammates can open a single, always-current link.

Usage:
    python scripts/generate_review.py output/2026-06-03_1100.md
    python scripts/generate_review.py output/xxx.md --upload      # publish to Pages
    python scripts/generate_review.py output/xxx.md -o custom.html
"""

import os
import re
import sys
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def parse_output_md(md_path: str):
    text = Path(md_path).read_text(encoding="utf-8")

    meta = {}
    first = text.splitlines()[0] if text.splitlines() else ""
    date_m = re.search(r'(\d{4}-\d{2}-\d{2})', first)
    if date_m:
        meta["Date"] = date_m.group(1)
    meta["Session"] = "PM" if re.search(r'\bPM\b', first) else "AM"

    topics = []
    for block in re.split(r'\n---\n', text):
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
        if title_m and body_m:
            topics.append({
                "ticker": ticker_m.group(1).strip() if ticker_m else "",
                "title": title_m.group(1).strip(),
                "body": body_m.group(1).strip().replace("\n", " "),
            })
    return meta, topics


def build_html(meta: dict, topics: list) -> str:
    date_str = meta.get("Date", datetime.now().strftime("%Y-%m-%d"))
    session_str = meta.get("Session", "AM")
    total = len(topics)

    js_topics = "[\n"
    for t in topics:
        def esc(s):
            return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', ' ')
        js_topics += (f'  {{ ticker: "{esc(t["ticker"])}", '
                      f'title: "{esc(t["title"])}", '
                      f'body: "{esc(t["body"])}" }},\n')
    js_topics += "]"

    progress_init = f"{1/total*100:.1f}" if total else "0"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Daily Stock Pulse — {date_str} {session_str}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    background: #0f1117; color: #e2e8f0;
    min-height: 100vh; display: flex; flex-direction: column;
    align-items: center; justify-content: center; padding: 24px;
  }}
  .container {{ width: 100%; max-width: 720px; }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 20px; }}
  .date-label {{ font-size: 13px; color: #64748b; letter-spacing: 0.05em; text-transform: uppercase; }}
  .session-badge {{ display: inline-block; background: #1e3a8a; color: #93c5fd; font-size: 12px; font-weight: 600; padding: 2px 10px; border-radius: 20px; margin-top: 5px; }}
  .progress-text {{ font-size: 28px; font-weight: 700; color: #f1f5f9; text-align: right; }}
  .progress-sub {{ font-size: 12px; color: #475569; text-align: right; margin-top: 2px; }}
  .progress-bar-wrap {{ height: 4px; background: #1e293b; border-radius: 2px; margin-bottom: 24px; overflow: hidden; }}
  .progress-bar-fill {{ height: 100%; background: linear-gradient(90deg, #3b82f6, #6366f1); border-radius: 2px; transition: width 0.3s ease; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 16px; padding: 24px 28px; margin-bottom: 20px; }}
  .ticker-tag {{ display: inline-block; background: #0f172a; border: 1px solid #334155; color: #94a3b8; font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 6px; letter-spacing: 0.08em; margin-bottom: 20px; }}
  .field-block {{ margin-bottom: 16px; }}
  .field-label {{ font-size: 11px; font-weight: 600; color: #475569; letter-spacing: 0.1em; text-transform: uppercase; margin-bottom: 6px; }}
  .field-content {{ font-size: 15px; line-height: 1.65; word-break: break-word; border-radius: 10px; padding: 12px 16px; margin-bottom: 9px; background: #0f172a; border: 1px solid #334155; }}
  .field-content.body {{ font-size: 14px; color: #cbd5e1; }}
  .copy-btn {{ width: 100%; padding: 10px; border: none; border-radius: 8px; font-size: 13px; font-weight: 600; cursor: pointer; transition: all 0.15s ease; }}
  .copy-title-btn {{ background: #1d4ed8; color: #fff; }}
  .copy-title-btn:hover {{ background: #2563eb; }}
  .copy-body-btn {{ background: #0f766e; color: #fff; }}
  .copy-body-btn:hover {{ background: #0d9488; }}
  .copy-btn.copied {{ background: #166534 !important; color: #bbf7d0 !important; }}
  .hint {{ font-size: 12px; color: #334155; text-align: center; margin: 14px 0; }}
  .hint kbd {{ background: #1e293b; border: 1px solid #334155; border-radius: 4px; padding: 1px 6px; font-size: 11px; color: #64748b; }}
  .nav {{ display: flex; gap: 12px; }}
  .nav-btn {{ flex: 1; padding: 13px; border-radius: 10px; border: 1px solid #334155; background: #1e293b; color: #94a3b8; font-size: 15px; font-weight: 600; cursor: pointer; transition: all 0.15s ease; }}
  .nav-btn:hover:not(:disabled) {{ background: #334155; color: #e2e8f0; border-color: #475569; }}
  .nav-btn:disabled {{ opacity: 0.25; cursor: not-allowed; }}
  .done-banner {{ display: none; text-align: center; padding: 28px; background: #14532d; border: 1px solid #166534; border-radius: 16px; color: #bbf7d0; font-size: 18px; font-weight: 600; margin-bottom: 20px; }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div>
      <div class="date-label">{date_str}</div>
      <div class="session-badge">{session_str}</div>
    </div>
    <div>
      <div class="progress-text" id="progressText">{"1 / " + str(total) if total else "0 / 0"}</div>
      <div class="progress-sub">briefs</div>
    </div>
  </div>

  <div class="progress-bar-wrap">
    <div class="progress-bar-fill" id="progressBar" style="width:{progress_init}%"></div>
  </div>

  <div id="doneBanner" class="done-banner">All done! {total} briefs reviewed.</div>

  <div id="card" class="card" {"style='display:none'" if total == 0 else ""}>
    <div class="ticker-tag" id="tickerTag"></div>
    <div class="field-block">
      <div class="field-label">Title</div>
      <div class="field-content" id="title"></div>
      <button class="copy-btn copy-title-btn" onclick="copyField('title')">Copy Title</button>
    </div>
    <div class="field-block">
      <div class="field-label">Body</div>
      <div class="field-content body" id="body"></div>
      <button class="copy-btn copy-body-btn" onclick="copyField('body')">Copy Body</button>
    </div>
  </div>

  <div class="hint">
    <kbd>&larr;</kbd> <kbd>&rarr;</kbd> navigate &nbsp;|&nbsp;
    <kbd>T</kbd> copy title &nbsp;|&nbsp;
    <kbd>B</kbd> copy body
  </div>

  <div class="nav">
    <button class="nav-btn" id="prevBtn" onclick="navigate(-1)" disabled>&larr; Prev</button>
    <button class="nav-btn" id="nextBtn" onclick="navigate(1)" {"disabled" if total == 0 else ""}>Next &rarr;</button>
  </div>
</div>
<script>
const topics = {js_topics};
let current = 0;

function render() {{
  if (!topics.length) return;
  const t = topics[current];
  document.getElementById('tickerTag').textContent = t.ticker || 'TOPIC';
  document.getElementById('title').textContent = t.title;
  document.getElementById('body').textContent  = t.body;
  document.getElementById('progressText').textContent = (current+1) + ' / ' + topics.length;
  document.getElementById('progressBar').style.width  = ((current+1)/topics.length*100) + '%';
  document.getElementById('prevBtn').disabled = current === 0;
  document.getElementById('nextBtn').disabled = current === topics.length - 1;
  document.getElementById('doneBanner').style.display = 'none';
  document.getElementById('card').style.display = '';
  resetBtns();
}}

function navigate(dir) {{
  const next = current + dir;
  if (next >= 0 && next < topics.length) {{ current = next; render(); }}
  else if (dir === 1 && current === topics.length - 1) {{
    document.getElementById('doneBanner').style.display = 'block';
    document.getElementById('card').style.display = 'none';
  }}
}}

function resetBtns() {{
  [['.copy-title-btn', 'Copy Title'], ['.copy-body-btn', 'Copy Body']].forEach(([sel, label]) => {{
    const btn = document.querySelector(sel);
    if (btn) {{ btn.textContent = label; btn.classList.remove('copied'); }}
  }});
}}

function copyField(field) {{
  const text = topics[current][field];
  const labelMap = {{ title: 'Copy Title', body: 'Copy Body' }};
  const selMap = {{ title: '.copy-title-btn', body: '.copy-body-btn' }};
  const btn = document.querySelector(selMap[field]);
  navigator.clipboard.writeText(text).then(() => {{
    btn.textContent = 'Copied!';
    btn.classList.add('copied');
    setTimeout(() => {{ btn.textContent = labelMap[field]; btn.classList.remove('copied'); }}, 1500);
  }});
}}

document.addEventListener('keydown', e => {{
  if (e.key === 'ArrowLeft')        navigate(-1);
  if (e.key === 'ArrowRight')       navigate(1);
  if (e.key.toLowerCase() === 't')  copyField('title');
  if (e.key.toLowerCase() === 'b')  copyField('body');
}});

render();
</script>
</body>
</html>"""


# ── Optional GitHub Pages publishing ───────────────────────────────────────────

def is_daily_review(html_path: str) -> bool:
    """
    Daily files (review_2026-06-03_1100.html) overwrite the fixed index.html.
    Named files (review_2026-06-01_earnings_preview.html) only get an archive
    page and never take over the home page.
    """
    stem = Path(html_path).stem
    return re.match(r"^review_\d{4}-\d{2}-\d{2}_\d{3,4}$", stem) is not None


def upload_to_github(html_path: str) -> str:
    """Publish the HTML via the GitHub Contents API and return the public URL."""
    import base64
    import requests

    token = os.getenv("GITHUB_TOKEN", "")
    owner = os.getenv("GITHUB_OWNER", "")
    repo = os.getenv("GITHUB_REPO", "")

    if not token or not owner or not repo:
        print("Missing GITHUB_TOKEN / GITHUB_OWNER / GITHUB_REPO, skipping upload")
        return ""

    html_content = Path(html_path).read_text(encoding="utf-8")
    encoded = base64.b64encode(html_content.encode("utf-8")).decode()
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github+json"}
    api_base = f"https://api.github.com/repos/{owner}/{repo}/contents"

    dated_name = Path(html_path).name
    daily = is_daily_review(html_path)
    targets = [dated_name] + (["index.html"] if daily else [])
    if not daily:
        print("  Non-daily content: archive page only, index.html untouched")
    for filename in targets:
        url = f"{api_base}/{filename}"
        r = requests.get(url, headers=headers, timeout=15)
        sha = r.json().get("sha") if r.status_code == 200 else None
        payload = {"message": f"update {filename}", "content": encoded,
                   **({"sha": sha} if sha else {})}
        r = requests.put(url, headers=headers, json=payload, timeout=30)
        if r.status_code in (200, 201):
            print(f"  pushed: {filename}")
        else:
            print(f"  failed {filename}: {r.status_code} {r.json().get('message','')}")

    site_url = f"https://{owner}.github.io/{repo}/"
    return site_url if daily else f"{site_url}{dated_name}"


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/generate_review.py <output_md_path> [--upload]")
        sys.exit(1)

    do_upload = "--upload" in sys.argv
    args = [a for a in sys.argv[1:] if a not in ("--upload", "--no-upload")]

    md_path = args[0]
    meta, topics = parse_output_md(md_path)
    print(f"Parsed {len(topics)} briefs")

    if not topics:
        print("No briefs found, check the file format")
        sys.exit(1)

    out_path = (args[args.index('-o') + 1] if '-o' in args
                else str(Path(md_path).parent / f"review_{Path(md_path).stem}.html"))

    Path(out_path).write_text(build_html(meta, topics), encoding="utf-8")
    print(f"Page generated: {out_path}")
    print("  keys: <- -> switch | T copy title | B copy body")

    if do_upload:
        print("\nPublishing to GitHub Pages...")
        public_url = upload_to_github(out_path)
        if public_url:
            print(f"\nPublic link: {public_url}")
    else:
        print("\nTip: add --upload to publish to GitHub Pages")

    print(f"\nAfter you publish, log your edits:\n   python scripts/learn_from_edits.py {md_path}")


if __name__ == "__main__":
    main()
