import numpy as np
import pytest

from msp.features import offline, online, skew
from msp.world import fares as fw


@pytest.fixture(scope="module")
def world(small_cfg):
    f = fw.simulate(small_cfg.world, {}, 3)
    s = fw.searches(small_cfg.world, 3)
    return f, s.take(np.arange(0, s.n, 7))


def test_offline_lags_match_the_fare_table(world):
    f, s = world
    raw = offline.compute(f, s, offline.BASE_FEATURES)
    for j, (name, lag) in enumerate(offline.LAGS.items()):
        k = s.k + lag
        ok = k <= fw.MAX_DAYS_OUT
        np.testing.assert_allclose(raw[ok, j], f.price[s.route[ok], s.d[ok], k[ok]], err_msg=name)


def test_hand_written_join_reads_the_future_and_point_in_time_does_not(world):
    f, s = world
    pit = offline.compute(f, s, ("price_ref_7d",), point_in_time=True)[:, 0]
    naive = offline.compute(f, s, ("price_ref_7d",), point_in_time=False)[:, 0]
    ok = s.k + 7 <= fw.MAX_DAYS_OUT
    np.testing.assert_allclose(pit[ok], f.price[s.route[ok], s.d[ok], s.k[ok] + 7])
    future = s.k >= 7
    np.testing.assert_allclose(naive[future], f.price[s.route[future], s.d[future], s.k[future] - 7])


def test_online_view_equals_offline_without_incidents(world):
    f, s = world
    day = 40
    sub = s.take(np.flatnonzero(s.t == day))
    view = online.serving_view(f, sub, day, offline.BASE_FEATURES, {}, set())
    off = offline.compute(f, sub, offline.BASE_FEATURES)
    np.testing.assert_allclose(view.raw, off, rtol=1e-9)
    assert not view.broken_fields and np.all(view.age_hours == 6)


def test_incidents_change_what_serving_sees_until_fixed(world):
    f, s = world
    day = 50
    sub = s.take(np.flatnonzero(s.t == day))
    inc = {
        "schema_rename": [{"start": 45, "feature": "price_lag_3d"}],
        "unit_change": [{"start": 48, "feature": "price_now", "factor": 100}],
        "feed_outage": [{"start": 49, "days": 3}],
    }
    v = online.serving_view(f, sub, day, offline.BASE_FEATURES, inc, set())
    assert set(v.broken_fields) == {"schema_rename:0", "unit_change:0", "feed_outage:0"}
    assert np.all(np.isnan(v.raw[:, 2])) and np.all(v.age_hours == 54)  # feed frozen at day 48: 6 h + two days
    fixed = online.serving_view(
        f, sub, day, offline.BASE_FEATURES, inc, {"schema_rename:0", "unit_change:0", "feed_outage:0"}
    )
    assert not fixed.broken_fields


def test_skew_check_names_the_broken_field(world):
    f, s = world
    sub = s.take(np.flatnonzero(s.t == 50))
    off = offline.compute(f, sub, offline.BASE_FEATURES)
    on = off.copy()
    on[:, 0] *= 100
    flagged = skew.compare(on, off, offline.BASE_FEATURES, 0.25)
    assert [x[0] for x in flagged] == ["price_now"]
    assert skew.compare(off, off, offline.BASE_FEATURES, 0.25) == []


def test_trino_sql_keeps_the_as_of_join():
    sql = offline.to_trino(offline.feature_sql(offline.BASE_FEATURES))
    assert "f.obs_day <= s.t" in sql and "STDDEV_SAMP" in sql


def test_online_store_reports_age():
    st = online.OnlineStore()
    st.put("1:80", {"price_now": 100.0}, at=1000.0)
    feats, age = st.get("1:80", now=1000.0 + 7200)
    assert feats == {"price_now": 100.0} and age == pytest.approx(2.0)
    assert st.get("nope")[0] is None
