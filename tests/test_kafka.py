import json
import os
import uuid

import pytest

from msp.features import kafka
from msp.features.online import OnlineStore

ALLOWED = ("price_now", "price_lag_1d")


def test_apply_writes_good_messages_and_rejects_bad_ones():
    st = OnlineStore()
    ok = json.dumps({"route": 1, "departure_day": 70, "features": {"price_now": 99}, "observed_at": 5.0}).encode()
    assert kafka.apply(st, ok, ALLOWED)
    assert st.get("1:70", now=5.0) == ({"price_now": 99.0}, 0.0)
    assert not kafka.apply(st, b"not json", ALLOWED)
    assert not kafka.apply(st, json.dumps({"route": 1}).encode(), ALLOWED)
    assert not kafka.apply(st, json.dumps({"route": 1, "departure_day": 2, "features": {"x": 1}}).encode(), ALLOWED)


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("KAFKA_BOOTSTRAP"), reason="needs a Kafka broker (KAFKA_BOOTSTRAP)")
def test_consumer_feeds_the_store_from_a_real_broker():
    from confluent_kafka import Producer

    bootstrap = os.environ["KAFKA_BOOTSTRAP"]
    topic = f"fare-snapshots-{uuid.uuid4().hex[:8]}"
    p = Producer({"bootstrap.servers": bootstrap})
    for i in range(50):
        p.produce(topic, json.dumps({"route": i % 5, "departure_day": 60 + i, "features": {"price_now": 100 + i}}))
    p.produce(topic, b"garbage")
    p.flush(10)
    st = OnlineStore()
    stats = kafka.consume(st, bootstrap, topic, ALLOWED, max_messages=51, group=f"t-{topic}")
    assert (stats.applied, stats.rejected) == (50, 1)
    assert st.get("4:109")[0] == {"price_now": 149.0}
