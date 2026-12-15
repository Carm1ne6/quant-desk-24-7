import numpy as np
import pandas as pd
import pytest

from qdesk.data import synthetic_market


@pytest.fixture(scope="session")
def market():
    """The default synthetic market (seed 7, 20 symbols, 2520 business days). Read-only: do not mutate."""
    return synthetic_market()


@pytest.fixture(scope="session")
def short_market():
    """A shorter market (1400 days) for checks that rerun every strategy several times."""
    return synthetic_market(n_days=1400, seed=3)


def frame(close, open_=None, index=None):
    """A small OHLCV frame from a list of closes (and opens)."""
    close = np.asarray(close, dtype=float)
    idx = index if index is not None else pd.bdate_range("2020-01-01", periods=len(close))
    o = close if open_ is None else np.asarray(open_, dtype=float)
    return pd.DataFrame({"open": o, "high": np.maximum(o, close) * 1.01, "low": np.minimum(o, close) * 0.99,
                         "close": close, "volume": 1e6}, index=idx)
