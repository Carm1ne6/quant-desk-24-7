import math
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from qdesk import gate
from qdesk.gate import (
    cluster_trials,
    deflated_sharpe,
    effective_trials,
    evaluate,
    expected_max_sharpe,
    gate_all,
    test_strategy,
)
from qdesk.strategies import REGISTRY


def test_thresholds_are_the_published_ones():
    assert gate.MIN_TRADES == 20
    assert gate.MIN_SHARPE_IS == 0.5 and gate.MIN_SHARPE_OOS == 0.5
    assert gate.MAX_DRAWDOWN == 0.35
    assert gate.MIN_WF_POSITIVE == 0.60
    assert gate.COST_STRESS == 2.0 and gate.MIN_CAGR_STRESSED == 0.0
    assert gate.MIN_DSR == 0.90
    assert gate.OOS_FRACTION == 0.30
    assert gate.CLUSTER_CORR == 0.70


def test_dsr_matches_the_papers_numerical_example():
    """Bailey and Lopez de Prado (2014), section 6: annual SR 2.5 on 5 years of daily data (T=1250),
    skew -3, kurtosis 10, N=100 trials with annualised Sharpe variance 1/2 -> DSR = 0.9004."""
    sr = 2.5 / math.sqrt(250)
    v = 0.5 / 250
    sr0 = expected_max_sharpe(100, v)
    a = NormalDist().inv_cdf(1 - 1 / 100)
    b = NormalDist().inv_cdf(1 - 1 / (100 * math.e))
    assert sr0 == pytest.approx(math.sqrt(v) * ((1 - 0.5772156649015329) * a + 0.5772156649015329 * b), rel=1e-12)
    assert sr0 == pytest.approx(0.1132, abs=5e-5)                          # the paper's SR0
    z = (sr - sr0) * math.sqrt(1249) / math.sqrt(1 + 3 * sr + 9 / 4 * sr ** 2)
    dsr = deflated_sharpe(sr, 100, 1250, -3.0, 10.0, v)
    assert dsr == pytest.approx(NormalDist().cdf(z), rel=1e-12)
    assert dsr == pytest.approx(0.9004, abs=5e-4)


def test_one_trial_is_the_probabilistic_sharpe():
    assert expected_max_sharpe(1, 0.01) == 0.0
    sr, T = 0.05, 1000
    psr = NormalDist().cdf(sr * math.sqrt(T - 1) / math.sqrt(1 + 0.5 * sr * sr))
    assert deflated_sharpe(sr, 1, T, 0.0, 3.0, 1 / T) == pytest.approx(psr)


def test_more_trials_deflate_more():
    args = dict(sr=0.06, T=2000, skew=0.0, kurt=3.0, sr_var=1 / 1999)
    one, ten, hundred = (deflated_sharpe(n_trials=n, **args) for n in (1, 10, 100))
    assert one > ten > hundred


def test_effective_trials_clusters_copies():
    rng = np.random.default_rng(0)
    base = rng.normal(0, 0.01, 2000)
    copies = [base + rng.normal(0, 0.002, 2000) for _ in range(30)]          # 30 re-tunes of one idea
    others = [rng.normal(0, 0.01, 2000) for _ in range(4)]                     # 4 different ideas
    m = np.column_stack(copies + others)
    assert effective_trials(m) == 5
    df = pd.DataFrame(m, columns=[f"t{i}" for i in range(m.shape[1])])
    assert effective_trials(df) == 5
    labels, srs = cluster_trials(df)
    assert len(set(labels[:30])) == 1 and len(srs) == 5
    assert effective_trials(np.zeros((100, 3))) == 1                         # flat trials are not ideas


def _series(values, start="2015-01-01"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)))


def _good_returns(n=2000, seed=0, mu=0.0012, sd=0.01):
    return _series(np.random.default_rng(seed).normal(mu, sd, n))


def test_a_strong_strategy_passes_every_test():
    r = _good_returns()
    split = int(len(r) * 0.7)
    rep = evaluate("good", r.iloc[:split], r.iloc[split:], r - 0.0001, [1.0, 1.2, 0.8, 1.5, 0.9], trades=50)
    assert rep.passed and rep.killer is None
    names = ["trades", "sharpe_is", "sharpe_oos", "max_dd", "walk_forward", "cost_2x", "dsr"]
    assert [t.name for t in rep.tests] == names
    assert all(t.passed for t in rep.tests)
    assert rep.verdict.startswith("good | SURVIVES | Sharpe ")
    assert rep.verdict.endswith("| -")
    assert len(rep.verdict.split(" | ")) == 6


def test_each_threshold_is_applied_exactly():
    r = _good_returns()
    split = int(len(r) * 0.7)
    ok = dict(returns_is=r.iloc[:split], returns_oos=r.iloc[split:], returns_2x_cost=r, trades=20)
    assert evaluate("x", wf_sharpes=[1, 1, 1, -1, -1], **ok).passed                     # 60% positive: pass
    rep = evaluate("x", wf_sharpes=[1, 1, -1, -1, -1], **ok)                           # 40%: fail
    assert not rep.passed and rep.killer.startswith("walk-forward 40% positive < 60%")
    rep = evaluate("x", wf_sharpes=[1] * 5, **{**ok, "trades": 19})
    assert not rep.passed and rep.killer == "trades 19 < 20"
    rep = evaluate("x", wf_sharpes=[1] * 5, **{**ok, "returns_2x_cost": r - 0.002})       # loses money at 2x
    assert [t.name for t in rep.failed] == ["cost_2x"]
    assert rep.verdict.split(" | ")[1] == "DIES"
    assert rep.verdict.split(" | ")[-1].startswith("CAGR at 2x costs")


def test_drawdown_and_out_of_sample_kill():
    r = _good_returns()
    crash = r.copy()
    crash.iloc[1500:1520] = -0.03                                              # a 45% drawdown in the OOS part
    split = int(len(r) * 0.7)
    rep = evaluate("crash", crash.iloc[:split], crash.iloc[split:], crash, [1] * 5, trades=40)
    names = [t.name for t in rep.failed]
    assert "max_dd" in names and "sharpe_oos" in names
    assert rep.max_dd > 0.35


def test_trial_matrix_counts_ideas_not_variants():
    r = _good_returns(seed=1)
    rng = np.random.default_rng(2)
    variants = pd.concat({f"v{i}": r + rng.normal(0, 0.001, len(r)) for i in range(30)}, axis=1)
    split = int(len(r) * 0.7)
    rep = evaluate("v0", r.iloc[:split], r.iloc[split:], r, [1] * 5, 50, n_trials=30, trial_matrix=variants)
    assert rep.n_trials == 30 and rep.n_trials_eff == 1
    rep_naive = evaluate("v0", r.iloc[:split], r.iloc[split:], r, [1] * 5, 50, n_trials=30)
    assert rep.dsr > rep_naive.dsr                    # 30 re-tunes of one idea do not deflate like 30 ideas
    rep_measured = evaluate("v0", r.iloc[:split], r.iloc[split:], r, [1] * 5, 50, trial_matrix=variants,
                            sr_var="trials")
    assert rep_measured.stats["sr_var"] >= 1 / (len(r) - 1)


def test_noise_dies():
    r = _series(np.random.default_rng(5).normal(0, 0.01, 2000))
    split = 1400
    rep = evaluate("noise", r.iloc[:split], r.iloc[split:], r, gate.walk_forward_sharpes(r), trades=100, n_trials=10)
    assert not rep.passed and rep.dsr < 0.9


def test_test_strategy_skips_cleanly_when_inputs_are_missing(market):
    rep = test_strategy(REGISTRY["bollerslev-vrp"], market)
    assert rep.skipped and not rep.passed and rep.status == "SKIPPED"
    assert rep.verdict.startswith("bollerslev-vrp | SKIPPED | ")
    assert rep.to_dict()["status"] == "SKIPPED"


def test_gate_all_keeps_order_and_counts_all_trials(market):
    strategies = list(REGISTRY.values())
    seen = []
    reports = gate_all(strategies, market, on_report=lambda r: seen.append(r.name))
    assert [r.name for r in reports] == list(REGISTRY) == seen
    tested = [r for r in reports if not r.skipped]
    assert all(r.n_trials == len(tested) for r in tested)
    assert all(1 <= r.n_trials_eff <= len(tested) for r in tested)
    for r in tested:
        d = r.to_dict()
        assert d["verdict"] == r.verdict and len(d["tests"]) == 7
