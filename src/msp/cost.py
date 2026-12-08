"""Compute cost of training runs. Rates and run lengths are config, not measured."""

from __future__ import annotations

from typing import Any


def training_run(cost: dict[str, Any], spot: bool) -> float:
    hours = cost["train_node_hours_full"]
    if spot:
        # a preempted run restarts from its last checkpoint: on average half the work again
        return hours * (1 + 0.5 * cost["spot_preemption_rate"]) * cost["spot_per_node_hour"]
    return hours * cost["on_demand_per_node_hour"]
