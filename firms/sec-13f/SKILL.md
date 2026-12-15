---
name: sec-13f
description: Reads the latest two 13F-HR filings of Citadel Advisors, Jane Street, Renaissance, Bridgewater, Two Sigma, D. E. Shaw, Millennium, AQR and Point72 straight from SEC EDGAR and reports what each bought, added, cut and sold last quarter, plus what most of them did. Use when the user asks what the big funds bought or sold, or before a strategy on a stock is approved.
---

# SEC 13F tracker

Ported from [`bots/sec-13f-tracker`](https://github.com/Carm1ne6/quant-strategies/tree/main/bots/sec-13f-tracker)
in Carm1ne6/quant-strategies to the standard library (no lxml, no requests). Code: `qdesk/sec13f.py`.

## What it pulls

Quarterly 13F-HR holdings reports from [SEC EDGAR](https://www.sec.gov/edgar): the submissions API
`https://data.sec.gov/submissions/` and the information tables under `https://www.sec.gov/Archives/edgar/data/`.
Free, no key. The CIK of every fund is checked against the name EDGAR has on file each run.

| Fund | CIK |
|---|---|
| Citadel Advisors | 1423053 |
| Jane Street | 1595888 |
| Renaissance | 1037389 |
| Bridgewater | 1350694 |
| Two Sigma | 1179392 |
| D. E. Shaw | 1009207 |
| Millennium | 1273087 |
| AQR | 1167557 |
| Point72 | 1603466 |

## Run

It needs the network. SEC asks every client for a contact in the User-Agent, so set yours first; the
command stops if it is missing.

```bash
export SEC_USER_AGENT="Your Name you@example.com"
qdesk 13f
qdesk 13f --funds "Citadel Advisors,Jane Street" --top 15
```

Writes `.desk/13f/<date>.csv` (every position change) and `.desk/13f/<date>.json` (the summary the brief
reads). Requests are cached for 12 hours in `.cache/sec/` and paced under SEC's 10 per second.

## Read the report

- **new / sold**: a CUSIP in this quarter and not the last, or the reverse. A renamed share class can show
  up as one exit plus one new line.
- **added / cut**: share change times the quarter-end price, in dollars.
- **consensus**: how many of the funds added (or cut) the same stock by more than $1M.
- Filings before 2023-01-03 reported values in thousands; the code multiplies them by 1000. Option rows
  (puts and calls) and bond principal rows are left out.

## Limits

A 13F only shows long US-listed positions, filed up to 45 days after the quarter ends. It is not a fund's
whole book: no shorts, no futures, no non-US positions. The desk uses it as context for the human, never as a
trade signal.
