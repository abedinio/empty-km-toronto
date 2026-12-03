"""D3: PTC trips by pickup ward x drop-off ward x hour.

Privacy suppression (readme): OD-hour cells with < 10 trips are rolled up to
community council and their ward shows "Not included elsewhere" (NIE). For
Toronto-internal trips we reallocate those to wards inside the stated council,
in proportion to the month's un-suppressed ward-pair volumes for the same
hour of day, with largest-remainder rounding (deterministic).
"""
from __future__ import annotations

from functools import lru_cache

import duckdb
import numpy as np
import pandas as pd

from .geo import WARD_COUNCIL, ward_label_map
from .paths import INTERIM, RAW

NIE = "Not included elsewhere"


def month_file(month: str):
    y, m = month.split("-")
    return RAW / f"trips_{y}" / f"trips_{y}{m}.csv"


@lru_cache
def load_month(month: str) -> pd.DataFrame:
    cache = INTERIM / f"trips_{month}.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    f = month_file(month)
    q = f"""
      select dt::date as dt, substr(pickup_hr::varchar, 1, 19)::timestamp as t_local,
             pickup_municipality as o_muni, pickup_community_council as o_cc, pickup_ward as o_ward,
             dropoff_municipality as d_muni, dropoff_community_council as d_cc, dropoff_ward as d_ward,
             trips_total::int as trips, fare_avg::double as fare_avg, distance_avg::double as distance_avg,
             waittime_avg::double as waittime_avg, duration_avg::double as duration_avg
      from read_csv('{f}', all_varchar=true, header=true)
    """
    d = duckdb.sql(q).df()
    d["hour"] = d.t_local.dt.hour
    d.to_parquet(cache)
    return d


def scope_summary(d: pd.DataFrame) -> pd.DataFrame:
    """Share of trips by scope category (for the report)."""
    tt = (d.o_muni == "Toronto") & (d.d_muni == "Toronto")
    cat = np.select(
        [tt & (d.o_ward != NIE) & (d.d_ward != NIE), tt,
         (d.o_muni == "Pearson Airport") | (d.d_muni == "Pearson Airport")],
        ["toronto_internal_ward_known", "toronto_internal_ward_suppressed", "pearson"], "other_municipality")
    s = d.groupby(cat).trips.sum()
    return (s / s.sum()).rename("share").to_frame().assign(trips=s)


def toronto_internal(d: pd.DataFrame) -> pd.DataFrame:
    """Toronto-internal OD-hour rows with ward codes; NIE rows reallocated within council."""
    labels = ward_label_map()
    tt = d[(d.o_muni == "Toronto") & (d.d_muni == "Toronto")].copy()
    known = tt[(tt.o_ward != NIE) & (tt.d_ward != NIE)].copy()
    supp = tt[(tt.o_ward == NIE) | (tt.d_ward == NIE)].copy()
    known["o"] = known.o_ward.map(labels)
    known["d"] = known.d_ward.map(labels)
    assert known.o.notna().all() and known.d.notna().all(), "ward label mismatch D3 vs D4"
    known["reallocated"] = False

    # weights: month totals by (hour, o, d) of known rows
    w = known.groupby(["hour", "o", "d"]).trips.sum()
    w_all = known.groupby(["o", "d"]).trips.sum()
    out = []
    for r in supp.itertuples(index=False):
        o_c = [labels[r.o_ward]] if r.o_ward != NIE else [k for k, v in WARD_COUNCIL.items() if v == r.o_cc]
        d_c = [labels[r.d_ward]] if r.d_ward != NIE else [k for k, v in WARD_COUNCIL.items() if v == r.d_cc]
        pairs = [(o, dd) for o in o_c for dd in d_c]
        wt = np.array([w.get((r.hour, o, dd), 0) for o, dd in pairs], float)
        if wt.sum() == 0:
            wt = np.array([w_all.get((o, dd), 0) for o, dd in pairs], float)
        if wt.sum() == 0:
            wt = np.ones(len(pairs))
        share = wt / wt.sum() * r.trips
        n = np.floor(share).astype(int)
        rem = r.trips - n.sum()
        if rem > 0:
            n[np.argsort(-(share - n))[:rem]] += 1
        for (o, dd), k in zip(pairs, n):
            if k > 0:
                out.append((r.dt, r.t_local, r.hour, o, dd, k, r.fare_avg, r.distance_avg, r.waittime_avg,
                            r.duration_avg, True))
    cols = ["dt", "t_local", "hour", "o", "d", "trips", "fare_avg", "distance_avg", "waittime_avg",
            "duration_avg", "reallocated"]
    re = pd.DataFrame(out, columns=cols)
    res = pd.concat([known[cols], re], ignore_index=True)
    assert res.trips.sum() == tt.trips.sum()
    return res


def window(month_df: pd.DataFrame, date: str, start_hour: int, end_hour_next: int) -> pd.DataFrame:
    """Rows from `date` start_hour:00 to date+1 end_hour_next:00 (local), Toronto-internal."""
    t0 = pd.Timestamp(date) + pd.Timedelta(hours=start_hour)
    t1 = pd.Timestamp(date) + pd.Timedelta(days=1, hours=end_hour_next)
    sub = month_df[(month_df.t_local >= t0) & (month_df.t_local < t1)]
    return toronto_internal(sub)


if __name__ == "__main__":
    import sys
    d = load_month(sys.argv[1] if len(sys.argv) > 1 else "2026-09")
    print(scope_summary(d))
    ti = toronto_internal(d[d.dt == d.dt.min()])
    print(ti.trips.sum(), ti.reallocated.mean())
