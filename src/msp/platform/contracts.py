"""Model contracts: one YAML file per model, owned by the team that owns the model.

A contract is the whole interface between a product team and the platform. It names the features (which must
exist in the platform's registry, so their offline definition is the platform's point-in-time SQL), the label
and its delay, the training schedule and compute, the serving SLOs, the release checks and the monthly budget.
Everything the platform runs for a model (Airflow DAG, alert rules, Trino SQL) is rendered from it.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from msp.features.offline import BASE_FEATURES

REGISTRY = frozenset(BASE_FEATURES)
CRON = re.compile(r"^(\S+\s+){4}\S+$")


class ContractError(ValueError):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Label(Strict):
    name: str
    delay_days: int = Field(ge=0, le=60)


class Training(Strict):
    schedule: str
    window_weeks: int = Field(ge=1, le=52)
    compute: Literal["spot", "on_demand"] = "spot"

    @field_validator("schedule")
    @classmethod
    def _cron(cls, v: str) -> str:
        if not CRON.match(v.strip()):
            raise ValueError(f"schedule must be a 5-field cron expression, got {v!r}")
        return v


class Serving(Strict):
    latency_p99_ms: int = Field(gt=0, le=2000)
    freshness_slo_hours: float = Field(gt=0, le=72)
    fallback: Literal["mask", "buy_now"] = "mask"


class Release(Strict):
    canary_share: float = Field(gt=0, le=0.5)
    parity_check: bool = True


class Monitoring(Strict):
    rate_shift_max: float = Field(gt=0, le=1)
    skew_mismatch_max: float = Field(default=0.05, gt=0, le=1)


class Eval(Strict):
    sample: int = Field(ge=100)
    max_wrong_price_rate: float = Field(gt=0, lt=1)
    confidence: float = Field(default=0.95, gt=0.5, lt=1)


class Contract(Strict):
    name: str
    owner: str
    description: str
    kind: Literal["tabular", "llm"]
    budget_eur_month: float = Field(gt=0)
    features: tuple[str, ...] = ()
    label: Label | None = None
    training: Training | None = None
    serving: Serving | None = None
    release: Release | None = None
    monitoring: Monitoring | None = None
    eval: Eval | None = None

    @field_validator("name")
    @classmethod
    def _slug(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z][a-z0-9_]{2,40}", v):
            raise ValueError("name must be a lowercase slug (letters, digits, underscores)")
        return v

    @model_validator(mode="after")
    def _by_kind(self) -> Contract:
        if self.kind == "tabular":
            missing = [k for k in ("label", "training", "serving", "release", "monitoring") if getattr(self, k) is None]
            if missing or not self.features:
                raise ValueError(f"a tabular contract needs features and {', '.join(missing) or 'nothing else'}")
            unknown = sorted(set(self.features) - REGISTRY)
            if unknown:
                raise ValueError(
                    f"features not in the platform registry: {', '.join(unknown)}. Add the definition to the "
                    "registry (point-in-time SQL) instead of computing it in the team's own job"
                )
            if "price_now" not in self.features:
                raise ValueError("fare models need price_now: every ratio is relative to it")
        elif self.eval is None:
            raise ValueError("an llm contract needs an eval section")
        return self


def parse(text: str, source: str = "<contract>") -> Contract:
    try:
        return Contract.model_validate(yaml.safe_load(text))
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "contract"
        raise ContractError(f"{source}: {where}: {first['msg']}") from None


def load_all(root: Path) -> list[Contract]:
    out = [parse(p.read_text(), p.name) for p in sorted((Path(root) / "contracts").glob("*.yml"))]
    names = [c.name for c in out]
    if len(set(names)) != len(names):
        raise ContractError("two contracts share a name")
    return out
