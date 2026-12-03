"""D2: per-vehicle per-hour operating data -> unit checks vs D1, hourly empty
shares (M1/M2/M3) by hour x day type, supply (vehicle-hours online), and
per-vehicle utilisation. Uses DuckDB; one month for the MVP."""
from __future__ import annotations

import sys

import duckdb
import numpy as np
import pandas as pd

from . import config
from .paths import INTERIM, PROCESSED, RAW
from .ptc_summary import add_measures, load as load_summary

NUM = ["reported_trips_started", "reported_trip_fractions", "routed_trips_started", "fares",
       "time_available", "time_enroute", "time_waiting", "time_ontrip",
       "dist_available_routed", "dist_enroute_routed", "dist_ontrip_routed", "dist_ontrip_reported"]
SUMS = ", ".join(f"sum({c}) as {c}" for c in NUM[4:] + ["reported_trips_started"])


def to_parquet(month: str) -> str:
    y, m = month.split("-")
    out = INTERIM / f"operating_{month}.parquet"
    if not out.exists():
        src = RAW / f"operating_hours_{y}" / f"operating_hours_{y}{m}.csv"
        casts = ", ".join(f"{c}::double as {c}" for c in NUM)
        duckdb.sql(f"""
          copy (select vehid, substr(hr, 1, 19)::timestamp as t_local, {casts},
                       toronto_boundary_crossed = 't' as boundary_crossed
                from read_csv('{src}', all_varchar=true, header=true))
          to '{out}' (format parquet, compression zstd)""")
    return str(out)


def main(month: str | None = None) -> None:
    cfg = config.load()
    month = month or cfg["month"]
    pq = to_parquet(month)
    con = duckdb.connect()
    con.sql(f"create view op as select *, time_available+time_enroute+time_waiting+time_ontrip as t_online "
            f"from '{pq}'")

    # Step 1 unit check: D2 summed by local date vs D1
    daily = con.sql(f"select t_local::date as dt, count(distinct vehid) as active_vehicles, {SUMS} "
                    f"from op group by 1 order by 1").df()
    d1 = load_summary()
    d1 = d1[d1.dt.dt.strftime("%Y-%m") == month]
    d1 = d1.set_index(d1.dt.dt.date)
    daily = daily.set_index("dt")
    cols = ["active_vehicles", "time_available", "time_enroute", "time_waiting", "time_ontrip",
            "dist_available_routed", "dist_enroute_routed", "dist_ontrip_routed", "dist_ontrip_reported",
            "reported_trips_started"]
    daily.index = pd.to_datetime(daily.index)
    d1.index = pd.to_datetime(d1.index)
    ratio = (daily[cols] / d1.loc[daily.index, cols]).astype(float)
    ratio.to_csv(PROCESSED / f"unitcheck_d2_over_d1_{month}.csv")
    print("D2/D1 ratio (min/median/max over days):")
    print(ratio.agg(["min", "median", "max"]).T.round(4))

    # Step 2 by hour x day type (local)
    hourly = con.sql(f"""
      select case when dayofweek(t_local) in (0,6) then 'weekend' else 'weekday' end as daytype,
             hour(t_local) as hour, count(distinct t_local::date) as n_days, {SUMS}
      from op group by all order by all""").df()
    hourly = add_measures(hourly)
    hourly["vehicles_online_avg"] = hourly.vehicle_hours_online / hourly.n_days
    hourly.to_csv(PROCESSED / f"hourly_measures_{month}.csv", index=False)

    # Step 3 supply: vehicle-hours online per clock hour (= average vehicles logged in)
    dh = con.sql("""select t_local, sum(t_online)/60 as vehicles_online, count(*) as vehicles_any,
                           sum(time_enroute+time_waiting+time_ontrip)/60 as vehicles_engaged,
                           sum(reported_trips_started) as trips_started
                    from op group by 1 order by 1""").df()
    dh.to_csv(PROCESSED / f"supply_by_hour_{month}.csv", index=False)
    peak = dh.assign(dt=dh.t_local.dt.date).groupby("dt").agg(
        peak_vehicles_online=("vehicles_online", "max"),
        peak_hour=("vehicles_online", lambda s: int(dh.loc[s.idxmax(), "t_local"].hour)),
        peak_vehicles_engaged=("vehicles_engaged", "max"))
    peak = peak.join(daily[["active_vehicles"]])
    peak.to_csv(PROCESSED / f"peak_supply_{month}.csv")
    print(peak.describe().round(0))

    # per-vehicle: weekly hours and utilisation by decile of hours worked
    pv = con.sql("""select vehid, sum(t_online)/60 as hours, sum(time_ontrip+time_waiting) / sum(t_online) as util,
                           (sum(time_available+time_enroute))/sum(t_online) as empty_time_share,
                           sum(dist_available_routed+dist_enroute_routed) /
                             nullif(sum(dist_available_routed+dist_enroute_routed+dist_ontrip_routed),0) as M1,
                           count(distinct t_local::date) as days
                    from op group by 1 having sum(t_online) > 0""").df()
    n_weeks = len(daily) / 7
    pv["hours_per_week"] = pv.hours / n_weeks
    pv["decile"] = pd.qcut(pv.hours.rank(method="first"), 10, labels=range(1, 11)).astype(int)
    dec = pv.groupby("decile").agg(vehicles=("vehid", "size"), hours_per_week_min=("hours_per_week", "min"),
                                   hours_per_week_max=("hours_per_week", "max"),
                                   hours_per_week_mean=("hours_per_week", "mean"),
                                   ontrip_time_share=("util", "median"), empty_time_share=("empty_time_share", "median"),
                                   M1_median=("M1", "median"), share_of_hours=("hours", "sum"))
    dec["share_of_hours"] /= dec.share_of_hours.sum()
    dec.to_csv(PROCESSED / f"vehicle_deciles_{month}.csv")
    print(dec.round(3))
    print("vehicles in month:", len(pv), " median hrs/week:", round(pv.hours_per_week.median(), 1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
