---
name: citadel
description: Two Citadel views for the desk. FastFill, Citadel Securities' order-handling algorithm as the SEC described it in Release 33-10280, rebuilt in Carm1ne6/citadel-fastfill and run on public crypto order books. And what Citadel Advisors bought, added, cut and sold last quarter, from its SEC 13F filing. Use when the user asks about stale quotes, latency gaps, "where the slow price lags", or what Citadel holds.
---

# Citadel

Two separate companies, two separate public records:

- **Citadel Securities**, the market maker: the SEC's order in Release 33-10280 describes the
  "algorithmic strategies" its execution business used to handle orders. One of them, FastFill, is rebuilt in
  [Carm1ne6/citadel-fastfill](https://github.com/Carm1ne6/citadel-fastfill) (MIT).
- **Citadel Advisors**, the hedge fund: its long US positions are public every quarter in its 13F-HR filing.

## 1. FastFill on live order books

The repo rebuilds the rules from the SEC's text and runs them on public BTC/USD order books from several
exchanges, to measure how often a slow quote lags the fast feeds and by how much. The algorithm's own code was
never published; this is a rebuild from the order's text, and the repo marks every assumption it adds.

```bash
git clone https://github.com/Carm1ne6/citadel-fastfill && cd citadel-fastfill
pip install -e .
citadel-fastfill live                                   # triggers as they happen
citadel-fastfill record --minutes 20 --out .desk/citadel/$(date +%F)
citadel-fastfill replay --data .desk/citadel/$(date +%F)
```

Read the repo's own README and `CLAUDE.md` before you run it: they are the reference for its commands.

How the desk uses it: before a quote-driven strategy goes to paper, the Execution Trader reports how often the
slow quote was stale in the last session. A high number means paper fills at the quoted price are optimistic.

## 2. What Citadel Advisors holds

```bash
export SEC_USER_AGENT="Your Name you@example.com"
qdesk 13f --funds "Citadel Advisors"
```

New positions, the biggest adds and cuts in estimated dollars, and full exits, latest quarter against the
one before. Details and caveats: [`firms/sec-13f/SKILL.md`](../sec-13f/SKILL.md).

## Rules

- Public data only. No keys, no orders.
- Quote only the SEC's own words from Release 33-10280. Call the rebuild a rebuild.
- A 13F is 45 days old and long-only. It is context, never a trade signal.
