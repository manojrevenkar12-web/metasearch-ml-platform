"""The fare-advice service: one contract's model behind HTTP, with the platform's serving rules.

POST /v1/advice      {"route": 3, "departure_day": 80} -> buy now or wait, with the model version and any fallback
POST /v1/fares       write online features for a route and departure (what the Kafka consumer does)
POST /v1/skew        mark a feature as broken (what the skew alert does) or repaired
GET  /v1/contracts   the contracts on the platform
GET  /healthz, /metrics
"""

from __future__ import annotations

import time
from collections import Counter
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from msp.platform.contracts import load_all
from msp.serving import model_store


class AdviceRequest(BaseModel):
    route: int = Field(ge=0)
    departure_day: int = Field(ge=0)


class FareUpdate(BaseModel):
    route: int = Field(ge=0)
    departure_day: int = Field(ge=0)
    features: dict[str, float]
    observed_at: float | None = None


class SkewFlag(BaseModel):
    feature: str
    broken: bool


def create_app(root: Path | str = ".", production: model_store.Production | None = None) -> FastAPI:
    root = Path(root)
    prod = production or model_store.load(root)
    contracts = load_all(root)
    counts: Counter[str] = Counter()
    latency: list[float] = []
    app = FastAPI(title="metasearch-ml-platform: fare advice", version="1.0.0")

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "model_version": prod.model.version, "features_in_store": len(prod.store.values)}

    @app.get("/v1/contracts")
    def list_contracts() -> list[dict]:
        return [c.model_dump(mode="json") for c in contracts]

    @app.post("/v1/advice")
    def advice(req: AdviceRequest) -> dict:
        t0 = time.perf_counter()
        try:
            out = model_store.advise(prod, req.route, req.departure_day)
        except KeyError as e:
            counts["not_found"] += 1
            raise HTTPException(404, str(e).strip("'")) from None
        counts[out["advice"]] += 1
        if out["fallback"]:
            counts["fallback"] += 1
        latency.append(time.perf_counter() - t0)
        return out

    @app.post("/v1/fares", status_code=204)
    def fares(u: FareUpdate) -> None:
        unknown = set(u.features) - set(prod.contract.features)
        if unknown:
            raise HTTPException(422, f"features not in the fare_advice contract: {', '.join(sorted(unknown))}")
        prod.store.put(prod.key(u.route, u.departure_day), u.features, at=u.observed_at)

    @app.post("/v1/skew")
    def skew(flag: SkewFlag) -> dict:
        if flag.feature not in prod.contract.features:
            raise HTTPException(422, f"{flag.feature} is not a feature of fare_advice")
        (prod.known_broken.add if flag.broken else prod.known_broken.discard)(flag.feature)
        return {"masked": sorted(prod.known_broken)}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        lines = ["# TYPE msp_advice_total counter"]
        lines += [f'msp_advice_total{{contract="fare_advice",outcome="{k}"}} {v}' for k, v in sorted(counts.items())]
        ages = [prod.store.get(k)[1] for k in list(prod.store.values)[:1000]]
        lines += [
            "# TYPE msp_feature_age_hours gauge",
            f'msp_feature_age_hours{{contract="fare_advice"}} {max(ages) if ages else 0:.3f}',
        ]
        buckets = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25)
        lines.append("# TYPE msp_request_seconds histogram")
        for b in buckets:
            lines.append(
                f'msp_request_seconds_bucket{{contract="fare_advice",le="{b}"}} {sum(x <= b for x in latency)}'
            )
        lines.append(f'msp_request_seconds_bucket{{contract="fare_advice",le="+Inf"}} {len(latency)}')
        lines.append(f'msp_request_seconds_count{{contract="fare_advice"}} {len(latency)}')
        lines.append(f'msp_request_seconds_sum{{contract="fare_advice"}} {sum(latency):.6f}')
        return "\n".join(lines) + "\n"

    return app
