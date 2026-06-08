# Generation rules

This is the editorial spec for the daily briefs. `generate_content.py` injects a
compact version of these rules into the model prompt; this file is the
human-readable source of truth and the place to tune the voice.

> **Language:** every Title and Body is written in `OUTPUT_LANGUAGE` (default
> `English`). Change that one env var to retarget the whole pipeline — none of
> the rules below are language-specific.

## Inputs (read before writing)

- `market_data.txt` — realtime price + percent change per symbol. **Every price
  or percent number in a brief must come from here. Never use a price from
  training data.** If a line carries an `[overnight: $X (+Y%)]` tag, the symbol
  moved more after hours — prefer that number for the headline and say
  "after hours" / "overnight" in the body.
- `news_data.txt` — last 7 days of headlines per symbol. The catalyst in every
  brief must trace back to a real headline here. Do not invent events.
- `stocks.txt` — the symbol list, one `Company Name TICKER` per line.

**Sector cross-check:** if a symbol fell hard but has no direct catalyst in its
own headlines, check the index entries (SPY / .SPX / QQQ). If an index headline
names a peer's miss ("Stocks fall on ServiceNow"), attribute the move to that
sector event ("dragged down with the group after X's report") rather than
inventing a company-specific problem.

## What to skip (don't write a brief)

- No nameable catalyst that day (earnings, a deal, policy, a product launch).
- Move under 2% and no major catalyst — no "calm / mild / flat" filler.
- Missing data — skip the symbol rather than write a placeholder.
- Highly correlated duplicates — pick one of QQQ / .IXIC, one of SPY / .SPX, etc.
- At most one broad-market / index brief per batch, and it needs a real hook.

**Earnings override:** a megacap (the Magnificent 7 and peers) on its report day
or the day after is always written, regardless of the size of the move — the
result itself is the catalyst. The same holds for any symbol that was in this
week's earnings preview: once it reports, write a result note within a day,
ignoring the percent-move and dedup thresholds. A result note (actual vs.
expected, after-hours reaction, next-quarter outlook) is a separate brief from
the preview.

## Title

- Short and scroll-stopping.
- **Ends with a question mark.** Only exception: a move of >=10% may use `!` or
  `!?`.
- Round percent moves to whole numbers; **never put an exact share price in the
  title.** Only show a percent when the move is >=5%.
- Lead with the ticker/company; don't open with broad-market throat-clearing.
- Catalyst must be specific ("DARPA quantum program"), never vague ("tech under
  pressure").
- A bullish framing usually beats a risk-warning framing.

## Body

- 2-3 sentences. First sentence: ticker + percent move + the key level/catalyst,
  no warm-up clause.
- Structure: catalyst -> key level / institutional data point -> risk or
  counterpoint -> forward question.
- **Last sentence is a forward-looking question** the reader can actually answer
  ("Chase $400 or wait for the pullback?"), not an analyst-only validation
  question and not editorial filler ("worth watching").
- Don't quote the exact wording of a research note; describe the market reaction.
- For a down name, three short questions are enough — no forced institutional view.

## Output format (strict, machine-parsed)

```
=== SYMBOL ===
Title: ...
Body: ...
```

One block per symbol, in `stocks.txt` order. `generate_content.py` rewrites this
into the `**Ticker:** / Title: / Body:` markdown that `generate_review.py` and
`learn_from_edits.py` parse.

## Using this file with the Claude CLI (optional)

`generate_content.py` already calls the API directly, so you don't need this.
But if you'd rather drive generation through the Claude CLI, point it at this
file and have it write to `output/YYYY-MM-DD_HHMM.md`:

```bash
claude --print "Follow prompt.md and write today's briefs to output/$(date +%F)_AM.md"
```
