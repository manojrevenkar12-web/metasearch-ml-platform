import json
import shutil

import pytest

from msp.lab import claims

from .conftest import ROOT


def test_check_reads_nested_metrics():
    res = {"summary": {"platform": {"x": 2.0}}, "comparisons": {"a": {"ci95": [1.0, 3.0]}}}
    out = claims.check(
        res,
        [
            {"id": "a", "metric": "summary.platform.x", "op": "<=", "value": 2},
            {"id": "b", "metric": "comparisons.a.ci95.0", "op": ">", "value": 0},
            {"id": "c", "metric": "summary.nope", "op": ">", "value": 0},
        ],
    )
    assert [c["held"] for c in out] == [True, True, False]


def test_committed_claims_hold_on_the_committed_dev_results():
    res = json.loads((ROOT / "results" / "dev.json").read_text())
    checked = claims.check(res, claims.load_claims(ROOT)["claims"])
    assert all(c["held"] for c in checked), [c["id"] for c in checked if not c["held"]]


def test_heldout_refuses_a_second_run(tmp_path):
    shutil.copytree(ROOT / "configs", tmp_path / "configs")
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "heldout.lock").write_text("{}")
    with pytest.raises(claims.HeldoutLocked):
        claims.run_heldout(tmp_path)
