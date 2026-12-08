import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from msp.world import fares as fw


def test_fares_are_positive_and_shaped(cfg):
    f = fw.simulate(cfg.world, {}, 1)
    assert f.price.shape == (cfg.world["fares"]["routes"], f.days, fw.MAX_DAYS_OUT + 1)
    assert np.all(f.price > 0)


def test_searches_arrive_in_order_and_fit_the_window(cfg):
    s = fw.searches(cfg.world, 1)
    assert np.all(np.diff(s.t) >= 0)
    assert s.k.min() >= 1 and s.k.max() <= cfg.world["fares"]["window_days"]
    assert s.n == cfg.world["fares"]["weeks"] * cfg.world["fares"]["searches_per_week"]


def test_same_seed_same_world(cfg):
    a, b = fw.simulate(cfg.world, {}, 5), fw.simulate(cfg.world, {}, 5)
    assert np.array_equal(a.price, b.price)


def test_drift_moves_the_sweet_spot(cfg):
    inc = {"drift": [{"start": 120, "sweet_spot_day": 18, "late_rise": 0.85}]}
    s = fw.searches(cfg.world, 2)
    before = fw.simulate(cfg.world, {}, 2)
    after = fw.simulate(cfg.world, inc, 2)
    m = (s.t >= 130) & (s.k >= 21) & (s.k <= 35)
    wait_before = fw.outcome(before, s, 7)[2][m].mean()
    wait_after = fw.outcome(after, s, 7)[2][m].mean()
    assert wait_after > wait_before + 0.1


@given(st.lists(st.tuples(st.floats(1, 1000), st.floats(1, 1000), st.booleans()), min_size=1, max_size=50))
def test_regret_is_never_negative_and_zero_for_the_right_call(rows):
    now = np.array([r[0] for r in rows])
    later = np.array([r[1] for r in rows])
    advice = np.array([r[2] for r in rows])
    reg = fw.regret(advice, now, later)
    assert np.all(reg >= 0)
    assert np.all(fw.regret(later < now, now, later) == 0)
