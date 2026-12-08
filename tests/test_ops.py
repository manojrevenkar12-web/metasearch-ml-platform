"""The 26-week simulation, on a small twelve-week world with every incident in it."""

import pytest

from msp.lab import ops


@pytest.fixture(scope="module")
def results(small_cfg):
    W = ops.build_world(small_cfg, "dev", 11)
    names = (
        "team_owned",
        "platform",
        "minus_pit",
        "minus_canary",
        "minus_pit_and_canary",
        "minus_skew_check",
        "minus_eval_gate",
        "minus_spot",
    )
    return {n: ops.run(small_cfg, W, n) for n in names}


def test_platform_beats_team_owned(results):
    assert results["platform"]["regret_per_1k"] < results["team_owned"]["regret_per_1k"]


def test_leak_needs_both_guards_off_to_ship(results):
    assert results["minus_pit_and_canary"]["leaky_model_served_days"] > 0
    assert results["minus_pit"]["leaky_model_served_days"] == 0
    assert results["minus_canary"]["leaky_model_served_days"] == 0
    assert results["minus_pit"]["releases_rejected"] >= 1
    leak = results["minus_pit_and_canary"]["leak"]
    assert leak["offline_auc"] > 0.95 and leak["online_auc"] < 0.7


def test_skew_check_finds_silent_incidents_fast(results):
    p, m = results["platform"], results["minus_skew_check"]
    assert p["silent_detect_days_max"] <= 1 < m["silent_detect_days_max"]
    assert p["searches_served_broken"] < m["searches_served_broken"]


def test_freshness_slo_detects_the_outage_the_same_day(results):
    assert results["platform"]["incidents"]["feed_outage:0"]["detected_after_days"] == 0


def test_eval_gate_blocks_the_bad_assistant(results):
    assert results["platform"]["assistant_bad_shipped"] == 0
    assert results["minus_eval_gate"]["assistant_bad_shipped"] == 1


def test_spot_is_cheaper(results):
    assert results["platform"]["training_cost"] < results["minus_spot"]["training_cost"]


def test_designs_share_the_world(small_cfg):
    W = ops.build_world(small_cfg, "dev", 11)
    a = ops.run(small_cfg, W, "platform")
    b = ops.run(small_cfg, W, "platform")
    assert a["regret_per_1k"] == b["regret_per_1k"]
