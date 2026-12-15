"""quant-desk-24-7: a research desk that tests published fund strategies and paper-trades the survivors.

Engine modules:
    qdesk.data        synthetic market (offline) and live loaders (Binance, Deribit DVOL, yfinance)
    qdesk.strategies  REGISTRY of fund strategies, each with its paper and its rule
    qdesk.backtest    vectorised daily backtest: signal at the close, fill at the next open
    qdesk.gate        the 7-test robustness gate and the Deflated Sharpe Ratio
    qdesk.critic      independent reruns that try to kill every survivor
    qdesk.portfolio   correlation merge, inverse-vol weights, vol target, fractional Kelly
    qdesk.risk        hard limits in code: drawdown throttle, daily loss halt, kill switch
    qdesk.broker      paper broker (and an Alpaca paper adapter). There is no live trading code.
    qdesk.store       the desk's JSON / JSONL files under .desk/

Paper trading only. Results on the synthetic market show that the machinery works, not that a
strategy makes money.
"""

__version__ = "0.1.0"

PAPER_ONLY = True
