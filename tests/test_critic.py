from qdesk import critic, gate
from qdesk.critic import review
from qdesk.strategies import REGISTRY, coin_flip, peek_tomorrow


def test_gate_passes_the_planted_lookahead_but_the_critic_kills_it(market):
    bug = peek_tomorrow()
    rep = gate.test_strategy(bug, market, n_trials=12)
    assert rep.passed                                            # spectacular and statistically "robust"
    c = review(bug, market, rep)
    assert c.verdict == "DISAGREE" and c.kills
    assert c.test == "future data" and "look-ahead" in c.flaw
    lag = next(x for x in c.checks if x.name == "lag +1")
    assert not lag.passed                                        # one more day of lag also exposes it
    assert c.line() == f"CRITIC | DISAGREE | {c.flaw} | future data"


def test_critic_agrees_with_a_genuine_survivor(market):
    st = REGISTRY["aqr-century-trend"]
    rep = gate.test_strategy(st, market, n_trials=10)
    assert rep.passed
    c = review(st, market, rep)
    assert c.verdict == "AGREE", c.checks
    assert [x.name for x in c.checks] == ["future data", "lag +1", "costs x2", "best market", "params +-50%"]
    assert all(x.passed for x in c.checks)
    assert c.line().startswith("CRITIC | AGREE | none found | ")


def test_critic_agrees_when_the_gate_already_killed_it(market):
    st = coin_flip(0)
    rep = gate.test_strategy(st, market, n_trials=10)
    assert not rep.passed
    c = review(st, market, rep)
    assert c.verdict == "AGREE" and c.flaw == rep.killer and not c.checks
    full = review(st, market, rep, full=True)
    assert full.verdict == "AGREE" and len(full.checks) == 5


def test_plateau_check_uses_the_four_nearest_settings():
    n = critic._neighbours(REGISTRY["aqr-tsmom"])
    assert n == [("lookback_days", 182), ("lookback_days", 548), ("vol_com", 30), ("vol_com", 90)]
    assert critic.KEEP == 0.5


def test_critic_report_serialises(market):
    c = review(REGISTRY["pairs-trading-gatev"], market)
    d = c.to_dict()
    assert d["line"] == c.line() and len(d["checks"]) == 5
