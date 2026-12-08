from pathlib import Path

import pytest

from msp.platform import contracts, render

ROOT = Path(__file__).resolve().parents[1]
BASE = """name: hotel_rank
owner: hotels
description: d
kind: tabular
budget_eur_month: 100
features: [price_now, vol_7d]
label: {name: y, delay_days: 7}
training: {schedule: "0 3 * * 1", window_weeks: 6}
serving: {latency_p99_ms: 50, freshness_slo_hours: 12}
release: {canary_share: 0.1}
monitoring: {rate_shift_max: 0.1}
"""


def test_committed_contracts_are_valid():
    names = [c.name for c in contracts.load_all(ROOT)]
    assert names == ["fare_advice", "price_alerts", "trip_assistant"]


def test_a_minimal_contract_parses():
    c = contracts.parse(BASE)
    assert c.training and c.training.compute == "spot" and c.release and c.release.parity_check


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("features: [price_now, vol_7d]", "features: [price_now, price_ref_7d]"), "not in the platform registry"),
        (("features: [price_now, vol_7d]", "features: [vol_7d]"), "need price_now"),
        (('schedule: "0 3 * * 1"', 'schedule: "weekly"'), "cron"),
        (("name: hotel_rank", "name: Hotel-Rank"), "slug"),
        (("canary_share: 0.1", "canary_share: 0.9"), "canary_share"),
        (("budget_eur_month: 100", "budget_eur_month: 100\nsurprise: 1"), "surprise"),
    ],
)
def test_bad_contracts_are_refused_with_a_reason(change, message):
    with pytest.raises(contracts.ContractError, match=message):
        contracts.parse(BASE.replace(*change), "hotel_rank.yml")


def test_llm_contract_needs_an_eval():
    with pytest.raises(contracts.ContractError, match="eval"):
        contracts.parse("name: bot_one\nowner: a\ndescription: d\nkind: llm\nbudget_eur_month: 1\n")


def test_rendered_files_are_current():
    for rel, text in render.outputs(contracts.load_all(ROOT)).items():
        assert (ROOT / rel).read_text() == text, f"{rel} is stale: run `msp render`"


def test_dags_compile_and_chain_the_release_checks():
    out = render.outputs(contracts.load_all(ROOT))
    for rel, text in out.items():
        if rel.endswith(".py"):
            compile(text, rel, "exec")
    assert "build_features >> train >> parity_canary >> release" in out["dags/fare_advice.py"]
    assert "eval_gate >> release" in out["dags/trip_assistant.py"]
