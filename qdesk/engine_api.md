# Engine API: what differs from the first contract

Everything in the contract exists with the agreed names and signatures. This page lists the decisions and
additions. Keyword arguments marked "extra" are optional, so the contract calls still work.

## data
- `synthetic_market()` has 20 symbols in two asset classes (`df.attrs["asset_class"]`):
  futures-like `MKT`, `TR1..TR8` (trend) and stocks `MR1..MR6` (mean reversion), `NZ1..NZ5` (noise).
  `df.attrs["planted"]` names the planted behaviour. A symbol's path depends only on `(seed, name)`.
- extra: `universe(prices, asset_class)`, `planted_edges()`, `load_deribit_dvol()` (DVOL implied vol, BTC/ETH,
  public API), `parse_binance_klines()`, `periods_per_year()` (252, or 365 when weekends trade), `describe()`.
- `load_binance()` pages 1000 candles per call and drops the candle that is still open.

## strategies
- `Strategy` extra fields: `rule`, `url`, `tune` (params the Critic moves), `universe` ("future", "stock" or
  None), `requires`. Extra methods: `applicable(prices)`, `describe()`.
- `NotApplicable` is raised when inputs are missing (BAB without a market proxy, VRP without implied vol).
- `universe_for(strategy, prices)` picks the paper's asset class. `gate.prepare/test_strategy/gate_all` and
  `critic.review` apply it; `Strategy.weights` itself trades whatever it is given.
- Registry names: `aqr-tsmom`, `aqr-century-trend`, `aqr-momentum-rank`, `aqr-betting-against-beta`,
  `avellaneda-lee-stat-arb`, `pairs-trading-gatev`, `worldquant-101`, `bollerslev-vrp`, `turtle-trading`,
  `bridgewater-all-weather`, `thorp-kelly-sizing`.
- Not registered on purpose: `peek_tomorrow()` (planted look-ahead bug) and `coin_flip(seed)` (control).
- VRP is skipped on the synthetic market (no implied vol). It runs with a `VIX`/`^VIX`/`DVOL` frame or an
  `iv` column. Vol-index frames are never traded by any strategy.

## backtest
- Fills at the next OPEN (`lag=1`); at the next close for frames without an `open` column. `lag < 1` raises.
- Weights drift with prices between fills; costs are charged on the gap between drifted and target weights.
- A trade = an order that opens, closes or flips a position, or moves it by >= 1% of equity.
- `Result` extras: `gross`, `costs`, `positions`, `pnl_by_symbol`, `periods_per_year`, `.metrics()`.
  `metrics(returns, ppy=None)`; `max_dd` is a positive fraction. Extra: `sharpe(returns)`.

## gate
- "Still profitable at 2x fees and slippage" = CAGR > 0 at 2x costs (`MIN_CAGR_STRESSED = 0.0`).
- Walk-forward = Sharpe of 5 consecutive equal periods of the net returns (`WF_PERIODS = 5`).
- DSR variance: by default `sr_var = 1/(T-1)`, the sampling variance of a Sharpe estimate with no skill, so
  SR0 is the best Sharpe that N zero-skill ideas would show by luck. N comes from correlation clustering of
  the trial matrix. `sr_var="trials"` measures the variance across clusters instead (much stricter when the
  trial set mixes Sharpe -4 and +2 ideas: with it nothing survives on the default market).
- `effective_trials()` returns an int; `cluster_trials()` returns labels and per-cluster Sharpes.
  Trials are matrix columns (DataFrame dates x trials, or an array of shape (n_obs, n_trials)).
- `GateReport` extras: `sharpe_is`, `sharpe_oos`, `max_dd`, `n_trials`, `n_trials_eff`, `killer`,
  `skipped`, `stats`, `returns`, `.status` ("SURVIVES", "DIES", "SKIPPED"), `.failed`, `.to_dict()`.
- extra: `prepare()` -> `Trial`, `trial_matrix(trials)`, `gate_all(strategies, prices, on_backtest=,
  on_report=)` which deflates every strategy against the whole trial set, `skipped_report()`.

## critic
- Five reruns: future data (weights on prices cut at 70% must equal the full-history weights), lag +1,
  costs x2, best market removed, params +-50%. Each must keep half the Sharpe (`KEEP = 0.5`).
- AGREE = reaches the gate's conclusion. On a gate failure it agrees without rerunning (`full=True` reruns).

## portfolio, risk, broker, store
- `allocate()` returns `Allocation(weights, merged, scale, est_vol, vols)`; `combine()` returns its weights.
  Weights multiply each strategy's own book. The 0.30 cap wins over the 12% vol target.
- extra: `book(weights_or_allocation, books, at=None)` -> symbol targets on a date.
- `RiskOfficer(limits=None, root=".desk")`. `check(..., now=None)`: pass `now` when replaying history, or old
  prices look stale. Hitting max drawdown writes the KILL file. extra: `approve(targets, current, ok, m)`.
- `PaperBroker(cash=10000, root=".desk", fee_bps=5, slip_bps=5, min_notional=1)`; extra `load()`, `mark()`,
  `equity()`, `weights()`; `rebalance(targets, prices_open, at=None)`.
- `Desk` also has `log_decision`, `log_verdict`, `set_winners`, `set_status`, `write_brief`, `kill`, `resume`.

## Speed (this machine)
`gate_all` over the 11 strategies on the default market: about 0.7 s. One Critic review: 0.2 to 0.7 s.
