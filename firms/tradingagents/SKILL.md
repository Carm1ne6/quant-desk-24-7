---
name: tradingagents
description: Ask TradingAgents (TauricResearch, Apache-2.0) for cited research on a ticker before a strategy that trades it is approved. Use when a strategy has passed the gate and the Critic and trades a stock or ETF, or when the human asks "what does the research say about X". TradingAgents researches and answers; it does not trade.
---

# TradingAgents research

**Runs on:** [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) (Apache-2.0),
a research terminal with Equity Research, Macro Strategy, Quant Research and Risk Analysis agents. Every figure
in its answer is marked with its source. This repo does not include its code: it calls the `tradingagents`
command.

## Setup

```bash
curl -fsSL https://tauric.ai/tradingagents/install.sh | sh     # or: npm i -g @tauric/tradingagents
tradingagents login chatgpt                                     # uses a ChatGPT plan; other providers in its docs
```

## Run

```bash
qdesk research SPY --strategy aqr-tsmom --dry-run   # print the question, send nothing
qdesk research SPY --strategy aqr-tsmom             # ask, then save the cited answer
```

The desk builds one question from the strategy's paper, its rule in the source's words and its settings, and
asks for: the ticker's regime over 12 months, whether that history suits the rule, the risks in the next
3 months, and what would show early that the strategy is not working. No price targets, no trade call.

`qdesk research` runs `tradingagents -p "<question>" --limit question.time=20m` and saves the answer to
`.desk/research/<date>-<TICKER>-<strategy>.md` with the exact question and exit code. If the answer has no
numbered sources, the command says so: treat its figures as unverified.

## How the desk uses it

- The Strategy Researcher runs it once for each new candidate that trades a stock or ETF, and posts the path.
- The Jane Street gate quiz can draw questions from it ("what in the research would make you switch it off?").
- It is context for the human. It never changes a gate result, a weight or a limit.

## Rules

- If `tradingagents` is not installed, say so. Never research from memory in its place.
- Quote figures only with their `[n]` source from the saved file.
