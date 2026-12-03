"""Data checks; skipped when the raw data has not been downloaded (`make data`)."""
import numpy as np
import pandas as pd
import pytest

from ekm.paths import PROCESSED, RAW

need = pytest.mark.skipif(not (RAW / "summary_stats.csv").exists(), reason="run `make data` first")


@need
def test_units_d2_matches_d1_within_1pct():
    f = PROCESSED / "unitcheck_d2_over_d1_2026-09.csv"
    if not f.exists():
        pytest.skip("run ptc_operating first")
    r = pd.read_csv(f, index_col=0)
    assert ((r - 1).abs() < 0.01).all().all()


@need
def test_ward_labels_match_d3():
    from ekm.geo import wards
    from ekm.ptc_trips import NIE, load_month
    d = load_month("2026-09")
    labels = set(d[d.o_muni == "Toronto"].o_ward) - {NIE}
    assert len(labels) == 25
    assert labels == set(wards().label)


@need
def test_demand_counts_and_km():
    from ekm import config, demand, scenario
    cfg = config.load()
    ctx, t, od, _ = scenario.trips_for(cfg["rep_weekday"], 1, cfg)
    c = demand.check(t, od)
    assert c["counts_equal"]
    assert abs(c["ontrip_km_ratio"] - 1) < 0.02


@need
def test_travel_model_ranges():
    from ekm.travel import TravelModel
    tm = TravelModel.load("travel_model_weekday_address_points.json")
    assert 1.0 <= tm.c_within <= 2.0 and 1.0 <= tm.c_between <= 2.0
    assert 10 <= min(tm.speed_kmh) and max(tm.speed_kmh) <= 60


@need
def test_suppressed_trips_conserved():
    from ekm.ptc_trips import load_month, toronto_internal
    d = load_month("2026-09")
    day = d[d.dt == d.dt.min()]
    tt = day[(day.o_muni == "Toronto") & (day.d_muni == "Toronto")]
    assert toronto_internal(day).trips.sum() == tt.trips.sum()
