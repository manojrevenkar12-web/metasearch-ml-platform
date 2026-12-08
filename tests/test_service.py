import time

import pytest
from fastapi.testclient import TestClient

from msp.serving.app import create_app

from .conftest import ROOT


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(ROOT))


def test_health_and_contracts(client):
    h = client.get("/healthz").json()
    assert h["ok"] and h["features_in_store"] > 1000
    assert {c["name"] for c in client.get("/v1/contracts").json()} == {"fare_advice", "price_alerts", "trip_assistant"}


def test_advice_names_the_model_and_the_feature_age(client):
    r = client.post("/v1/advice", json={"route": 3, "departure_day": 80}).json()
    assert r["advice"] in {"wait", "buy_now"} and 0 <= r["p_wait_cheaper"] <= 1
    assert r["model_version"] == "fare_advice-d56" and r["fallback"] is None


def test_unknown_route_is_404(client):
    assert client.post("/v1/advice", json={"route": 999, "departure_day": 80}).status_code == 404


def test_skew_flag_masks_the_feature_until_repaired(client):
    client.post("/v1/skew", json={"feature": "price_lag_3d", "broken": True})
    r = client.post("/v1/advice", json={"route": 1, "departure_day": 70}).json()
    assert r["masked_features"] == ["price_lag_3d"] and r["fallback"] == "mask"
    client.post("/v1/skew", json={"feature": "price_lag_3d", "broken": False})
    assert client.post("/v1/advice", json={"route": 1, "departure_day": 70}).json()["fallback"] is None


def test_stale_features_are_masked(client):
    feats = {"price_now": 120.0, "price_lag_1d": 118.0, "price_lag_3d": 121.0, "price_lag_7d": 125.0, "vol_7d": 0.03}
    assert (
        client.post(
            "/v1/fares",
            json={"route": 2, "departure_day": 90, "features": feats, "observed_at": time.time() - 30 * 3600},
        ).status_code
        == 204
    )
    r = client.post("/v1/advice", json={"route": 2, "departure_day": 90}).json()
    assert r["feature_age_hours"] >= 30 and len(r["masked_features"]) == 5


def test_writes_outside_the_contract_are_refused(client):
    r = client.post("/v1/fares", json={"route": 2, "departure_day": 90, "features": {"price_ref_7d": 1.0}})
    assert r.status_code == 422


def test_metrics_are_prometheus_text(client):
    client.post("/v1/advice", json={"route": 3, "departure_day": 80})
    text = client.get("/metrics").text
    assert "msp_request_seconds_bucket" in text and 'msp_advice_total{contract="fare_advice"' in text
