# NOTICE

quant-desk-24-7 is released under the MIT License (see `LICENSE`), Copyright (c) 2026 Carm1ne6.
It builds on the work below. Where code or a written specification was adapted from an MIT-licensed repository,
that repository's copyright line is kept here, as its license requires.

## Code and specifications adapted

### Carm1ne6/quant-strategies (MIT)
Copyright (c) 2026 Carm1ne6. https://github.com/Carm1ne6/quant-strategies

- The strategies in `qdesk/strategies/` are ported from its `strategies/` folder, with their papers and quotes.
- `qdesk/sec13f.py` is a standard-library port of `bots/sec-13f-tracker` (fund list, CIKs, the comparison logic).
- `firms/jane-street-gate/SKILL.md` and `firms/citadel/SKILL.md` adapt its `skills/jane-street-gate` and
  `skills/citadel-fastfill`.
- `astra/night.sh` and `astra/setup.sh` follow its `astra/` scripts (headless `codex exec`, `ASTRA_EFFORT=persistent`).

### roan-maverick/ai-trading-strategy-agents (MIT)
Copyright (c) 2026 roan-maverick. https://github.com/roan-maverick/ai-trading-strategy-agents

- The 7-test robustness gate in `qdesk/gate.py` follows its specification: 20+ trades, Sharpe >= 0.5 in-sample,
  Sharpe >= 0.5 out-of-sample on the last 30%, max drawdown <= 35%, positive Sharpe in >= 60% of walk-forward
  periods, profitable at 2x fees and slippage, Deflated Sharpe >= 0.90 with correlation-clustered trials.
- `cluster_trials()` (greedy correlation clustering of trials) and `expected_max_sharpe()` in `qdesk/gate.py` are
  adapted from its `src/atsa/backtest/metrics.py`.

### roan-maverick/Grok-Bot-Trader (MIT)
Copyright (c) 2026 roan-maverick. https://github.com/roan-maverick/Grok-Bot-Trader

- The 7-agent desk (Chief of Staff, Market Scout, Strategy Researcher, Validator, Portfolio Manager, Risk Officer,
  Execution Trader), their schedules and limits, the role-card format in `bots/`, `routines/ROUTINES.md` and the
  `GROKBOT.md` playbook format.
- The scheduler in `qdesk/supervisor.py` (the `Job` class and the parallel trade loop) is adapted from its
  `supervisor.py`. The Portfolio Manager steps in `qdesk/portfolio.py` and the Risk Officer math in
  `qdesk/risk.py` follow its agents.

### roan-maverick/tradingview-indicator-for-GPT-6.3-ASTRA (MIT)
Copyright (c) 2026 roan-maverick. https://github.com/roan-maverick/tradingview-indicator-for-GPT-6.3-ASTRA

- `qdesk/tradingview.py` adapts `examples/webhook_receiver.py` and accepts its `gpt-6.3-astra/v1` packet schema.
  The Pine indicator itself lives in that repository.

## Used, not included

### janestreet/agent_skills (MIT)
Copyright (c) 2026 Jane Street Group, LLC. https://github.com/janestreet/agent_skills

The Jane Street gate runs Jane Street's `socratic-tutor` skill. It is cloned from Jane Street's repository at
setup (`astra/setup.sh`, `GROKBOT.md`), not copied into this one. The quote in the docs is from its README.

### TauricResearch/TradingAgents (Apache-2.0)
https://github.com/TauricResearch/TradingAgents

`qdesk research` calls the `tradingagents` command line that the user installs. None of its code is in this
repository.

### openai/codex (Apache-2.0)
https://github.com/openai/codex

`astra/night.sh` calls the `codex` command line that the user installs.

### Carm1ne6/citadel-fastfill (MIT)
Copyright (c) 2026 Carm1ne6. https://github.com/Carm1ne6/citadel-fastfill

Referenced by `firms/citadel/SKILL.md`; installed separately.

## Data sources

- SEC EDGAR (13F-HR filings): public, no key. SEC asks for a contact in the User-Agent (`SEC_USER_AGENT`).
- Binance public market data (data-api.binance.vision) and Deribit's public DVOL index: no key.
- Yahoo Finance through the optional `yfinance` package.
- SEC Release 33-10280 (January 13, 2017), the order describing Citadel Securities' "algorithmic strategies".

## Papers

- Moskowitz, Ooi, Pedersen (2012). Time Series Momentum. Journal of Financial Economics 104, 228-250.
- Hurst, Ooi, Pedersen (2017). A Century of Evidence on Trend-Following Investing. Journal of Portfolio Management.
- Asness, Moskowitz, Pedersen (2013). Value and Momentum Everywhere. Journal of Finance 68(3).
- Frazzini, Pedersen (2014). Betting Against Beta. Journal of Financial Economics 111(1).
- Avellaneda, Lee (2010). Statistical Arbitrage in the U.S. Equities Market. Quantitative Finance 10(7).
- Gatev, Goetzmann, Rouwenhorst (2006). Pairs Trading: Performance of a Relative-Value Arbitrage Rule. Review of
  Financial Studies 19(3).
- Kakushadze (2016). 101 Formulaic Alphas. Wilmott 2016(84). arXiv:1601.00991.
- Bollerslev, Tauchen, Zhou (2009). Expected Stock Returns and Variance Risk Premia. Review of Financial Studies 22(11).
- Original Turtle Trading Rules (Richard Dennis and William Eckhardt's rules, published by an original Turtle).
- Bridgewater Associates (2012). The All Weather Story.
- Thorp (2006). The Kelly Criterion in Blackjack, Sports Betting, and the Stock Market.
- Bailey, Lopez de Prado (2014). The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting
  and Non-Normality. Journal of Portfolio Management 40(5).

## Names

GPT-6.3 Astra and Codex are OpenAI's. Grok Bot is xAI's. Jane Street, Citadel, AQR, WorldQuant, Bridgewater and
the other firms named here are their owners' names, used to say whose published work a strategy or skill comes
from. None of them made, reviewed or endorses this repository.
