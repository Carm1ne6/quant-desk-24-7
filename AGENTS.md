# AGENTS.md

Rules for any coding agent in this repository: GPT-6.3 Astra in Codex, Codex with another model, Claude Code,
or a Grok Bot with a terminal. Read this file, then `RESEARCH.md` before any research work.

## What this repo is

A paper-trading research desk. Strategies that hedge funds and their researchers published are rebuilt in
`qdesk/strategies/`, put through a 7-test gate, attacked by a Critic, and only the survivors reach a **paper**
account, after the human passes the Jane Street gate quiz. There is no live-trading code, and there must never be.

## Where everything lives

| Path | What it is | You may edit it |
|---|---|---|
| `qdesk/strategies/` | one file per strategy: `STRATEGY = Strategy(name, firm, paper, quote, params, fn, ...)` | yes, during research (see RESEARCH.md) |
| `research/<strategy>/<date>.md` | your research notes for one night | yes |
| `tests/` | the test suite | add tests for a strategy you changed; never weaken an existing test |
| `qdesk/gate.py` | the 7 tests and their thresholds, the Deflated Sharpe Ratio | **no** |
| `qdesk/critic.py` | the Critic's reruns | **no** |
| `qdesk/risk.py`, `qdesk/broker.py` | risk limits, kill switch, paper broker | **no** |
| `qdesk/config.py` | settings; `RISK_DEFAULTS` are the code limits | **no** |
| `qdesk/backtest.py`, `qdesk/data.py`, `qdesk/portfolio.py`, `qdesk/store.py` | the engine | only to fix a bug you can show with a failing test, in its own PR |
| `qdesk/agents/`, `qdesk/supervisor.py`, `qdesk/cli.py` | the 24/7 desk and the `qdesk` command | only to fix a bug, in its own PR |
| `desk.yaml`, `.desk/` | the human's settings and the desk's records | **never** |
| `bots/`, `routines/`, `GROKBOT.md` | Grok Bot role cards and schedules | no |
| `firms/` | skills: Jane Street gate, Citadel, SEC 13F, TradingAgents | no |
| `astra/` | the night shift: `setup.sh`, `night.sh`, `prompts/night.md` | no |

## Commands

```bash
pip install -e .                         # once
python -m pytest -q                      # the tests; they run offline
qdesk demo                               # the whole desk on the synthetic market, offline
qdesk strategies --json                  # every strategy: firm, paper, url, quote, rule, params, source file
qdesk gate <strategy> --lock-months 24   # while you tune: the last 24 months stay hidden
qdesk gate <strategy>                    # once, at the end: the verdict line
qdesk critic <strategy>                  # once, at the end: the Critic line
```

`qdesk` reads `desk.yaml` if it exists. Without it, everything runs on the offline synthetic market.

## House rules

1. **Paper only.** Never write code that places a live order, never add a live broker, never change the paper
   URL of the Alpaca adapter.
2. **Never edit a risk limit**, a gate threshold or the Critic, and never edit a test so a strategy passes.
   Limits live in code (`qdesk/risk.py`, `RISK_DEFAULTS` in `qdesk/config.py`); `desk.yaml` can only tighten them.
3. **Every number comes from a file the code wrote.** Copy numbers from command output or from files under
   `.desk/`. Name the command or file next to the number. Never round up, never estimate, never fill a gap
   from memory.
4. **Synthetic is synthetic.** Results on the synthetic market show that the machinery works. Never present
   them as evidence that a strategy makes money.
5. **Never merge, never push to `main`.** Research goes on a branch `research/<strategy>-<date>` and a pull
   request whose title is the verdict line. A human merges.
6. **No keys.** Never ask for, print, store or commit an API key. Market data here is public.
7. **No promises.** Write what a test showed, not what a strategy will do.
8. A strategy that dies is a good result. Report it with the same care as a survivor.

## The verdict line

`qdesk gate` ends with one line in this format, and it is the title of every research PR:

```
STRATEGY | SURVIVES or DIES | SHARPE IS / OOS | MAX DD | DSR | WHAT KILLED IT
```

The Critic answers on the PR with:

```
CRITIC | AGREE or DISAGREE | flaw | test
```
