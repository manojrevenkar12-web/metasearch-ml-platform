"""Kafka consumer that keeps the online store fed from the fare-snapshot topic.

Messages are JSON: {"route": 3, "departure_day": 80, "features": {...}, "observed_at": 1765190000.0}.
`apply` is the pure part (tested without a broker); `consume` wraps confluent-kafka and is exercised against
a real Redpanda broker in CI. A message that does not parse is counted and skipped, never retried forever.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from msp.features.online import OnlineStore


@dataclass
class ConsumeStats:
    applied: int = 0
    rejected: int = 0


def apply(store: OnlineStore, payload: bytes, allowed: tuple[str, ...]) -> bool:
    try:
        m = json.loads(payload)
        route, dep, feats = int(m["route"]), int(m["departure_day"]), m["features"]
        if not isinstance(feats, dict) or set(feats) - set(allowed):
            return False
        store.put(f"{route}:{dep}", {k: float(v) for k, v in feats.items()}, at=m.get("observed_at"))
        return True
    except (ValueError, KeyError, TypeError):
        return False


def consume(
    store: OnlineStore,
    bootstrap: str,
    topic: str,
    allowed: tuple[str, ...],
    max_messages: int,
    group: str = "msp-online-store",
    timeout_s: float = 30.0,
) -> ConsumeStats:
    from confluent_kafka import Consumer  # optional dependency: the `kafka` extra

    c = Consumer(
        {
            "bootstrap.servers": bootstrap,
            "group.id": group,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
        }
    )
    c.subscribe([topic])
    stats = ConsumeStats()
    import time

    deadline = time.monotonic() + timeout_s
    try:
        while stats.applied + stats.rejected < max_messages and time.monotonic() < deadline:
            msg = c.poll(1.0)
            if msg is None or msg.error():
                continue
            if apply(store, msg.value() or b"", allowed):
                stats.applied += 1
            else:
                stats.rejected += 1
            c.commit(message=msg, asynchronous=False)
    finally:
        c.close()
    return stats
