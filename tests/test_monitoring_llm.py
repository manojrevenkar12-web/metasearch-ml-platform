import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from msp.llm import evals
from msp.monitoring.drift import psi
from msp.rng import stream


@settings(max_examples=40)
@given(st.lists(st.floats(-1e3, 1e3), min_size=20, max_size=200))
def test_psi_of_a_sample_with_itself_is_zero(xs):
    x = np.array(xs)
    assert psi(x, x) < 1e-9


def test_psi_grows_with_a_shift():
    g = stream(1, "t")
    a = g.normal(0, 1, 5000)
    assert psi(a, a + 0.1) < psi(a, a + 1.0)
    assert psi(a, a + 1.0) > 0.25


def test_checker_finds_a_wrong_price():
    g = stream(2, "t")
    inv = evals.synthetic_inventory(g, 50)
    texts, wrong = evals.answers(g, inv, 400, 0.1)
    flagged = np.array([not evals.grounded(t, inv) for t in texts])
    assert np.array_equal(flagged, wrong)


@given(st.integers(0, 200), st.integers(200, 3000))
def test_wilson_upper_bound_is_above_the_observed_rate(k, n):
    assert evals.wilson_upper(k, n) >= k / n


def test_gate_passes_the_base_rate_and_blocks_a_bad_version():
    ok = [evals.gate(stream(s, "g"), 0.008, 1500, 0.018).passed for s in range(20)]
    bad = [evals.gate(stream(s, "g"), 0.025, 1500, 0.018).passed for s in range(20)]
    assert sum(ok) >= 18 and sum(bad) == 0
