# Contributing

Thanks for helping. The bar is simple: every claim checkable, every number from code, paper trading only.

## Set up

```bash
git clone https://github.com/Carm1ne6/quant-desk-24-7 && cd quant-desk-24-7
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
qdesk demo
```

The tests and the demo run offline.

## A new strategy

1. One file in `qdesk/strategies/`, with `STRATEGY = Strategy(...)`: the firm, the paper's citation, its `url`,
   a short exact quote of the paper's own words, the paper's settings as `params`, and the parameters the Critic
   may move in `tune`.
2. Row t of the weights may only use data up to the close of t. `tests/` checks this for every registered
   strategy by changing future prices.
3. Register it in `qdesk/strategies/__init__.py`.
4. Run `qdesk gate <name>` and `qdesk critic <name>` and put both outputs in the PR. The PR title is the verdict
   line. A strategy that dies is welcome too.

## Never

- Live-trading code, a live broker, or keys in the repo.
- A change to a gate threshold, the Critic or a risk limit in the same PR as a strategy.
- Performance claims. Synthetic results show that the machinery works, nothing more.
- Long dashes in docs. Plain, short sentences.

## Style

Python 3.10+, type hints, numpy and pandas only (requests and yfinance are optional extras). Keep functions
small and documented, and write a test for every bug you fix.
