"""D1: PTC daily summary -> empty-share measures M1/M2/M3, monthly series,
representative days and the routed-vs-reported reconciliation inputs."""
from __future__ import annotations

import pandas as pd
import yaml

from . import config
from .paths import PROCESSED, RAW


def load() -> pd.DataFrame:
    d = pd.read_csv(RAW / "summary_stats.csv", parse_dates=["dt"]).drop(columns=["_id"], errors="ignore")
    return d.sort_values("dt").reset_index(drop=True)


def add_measures(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    empty_r = d.dist_available_routed + d.dist_enroute_routed
    d["routed_total_km"] = empty_r + d.dist_ontrip_routed
    d["M1_routed"] = empty_r / d.routed_total_km
    d["M2_mixed"] = empty_r / (empty_r + d.dist_ontrip_reported)
    tt = d.time_available + d.time_enroute + d.time_waiting + d.time_ontrip
    d["M3_time"] = (d.time_available + d.time_enroute) / tt
    d["enroute_share_routed"] = d.dist_enroute_routed / d.routed_total_km
    d["available_share_routed"] = d.dist_available_routed / d.routed_total_km
    d["vehicle_hours_online"] = tt / 60
    if "active_vehicles" in d:
        d["hours_per_active_vehicle"] = d.vehicle_hours_online / d.active_vehicles
    d["ontrip_reported_over_routed"] = d.dist_ontrip_reported / d.dist_ontrip_routed
    # km/day the paper's headline would correspond to (available + enroute routed)
    d["empty_km_routed"] = empty_r
    return d


def pick_rep_days(d: pd.DataFrame, cfg: dict) -> dict:
    m = d[d.dt.dt.strftime("%Y-%m") == cfg["month"]].copy()
    m = m[~m.dt.dt.strftime("%Y-%m-%d").isin(cfg.get("holidays", []))]

    def median_day(sub):
        sub = sub.sort_values("reported_trips_started")
        return sub.iloc[(len(sub) - 1) // 2]

    wk = median_day(m[m.dt.dt.day_of_week.isin([1, 2, 3])])
    sa = median_day(m[m.dt.dt.day_of_week == 5])
    return {
        "rep_weekday": wk["dt"].strftime("%Y-%m-%d"),
        "rep_saturday": sa["dt"].strftime("%Y-%m-%d"),
        "target_mean_wait_min": float(round(wk.waittime_nonwav_avg, 2)),
        "target_mean_wait_min_saturday": float(round(sa.waittime_nonwav_avg, 2)),
        "month_median_wait_min": float(m.waittime_nonwav_avg.median()),
    }


def main() -> None:
    cfg = config.load()
    d = add_measures(load())
    ops = d[d.dt >= "2020-01-01"]
    ops.to_csv(PROCESSED / "daily_measures.csv", index=False)

    monthly = (ops.set_index("dt").resample("MS").agg({
        "dist_available_routed": "sum", "dist_enroute_routed": "sum", "dist_ontrip_routed": "sum",
        "dist_ontrip_reported": "sum", "time_available": "sum", "time_enroute": "sum",
        "time_waiting": "sum", "time_ontrip": "sum", "reported_trips_started": "mean",
        "active_vehicles": "mean", "waittime_nonwav_avg": "mean"}).reset_index())
    monthly = add_measures(monthly)
    monthly.to_csv(PROCESSED / "monthly_measures.csv", index=False)

    yearly = ops.groupby(ops.dt.dt.year).agg({
        "dist_available_routed": "sum", "dist_enroute_routed": "sum", "dist_ontrip_routed": "sum",
        "dist_ontrip_reported": "sum", "time_available": "sum", "time_enroute": "sum",
        "time_waiting": "sum", "time_ontrip": "sum", "reported_trips_started": "mean",
        "active_vehicles": "mean", "dt": "count"}).rename(columns={"dt": "n_days"})
    yearly = add_measures(yearly)
    for c in ["dist_available_routed", "dist_enroute_routed", "dist_ontrip_routed", "dist_ontrip_reported",
              "empty_km_routed", "routed_total_km"]:
        yearly[c + "_per_day"] = yearly[c] / yearly.n_days
    yearly.index.name = "year"
    yearly.to_csv(PROCESSED / "yearly_measures.csv")

    rep = pick_rep_days(d, cfg)
    with open(PROCESSED / "rep_days.yaml", "w") as f:
        yaml.safe_dump(rep, f)
    print(rep)
    cols = ["M1_routed", "M2_mixed", "M3_time", "routed_total_km_per_day", "empty_km_routed_per_day",
            "dist_ontrip_reported_per_day", "ontrip_reported_over_routed", "active_vehicles"]
    print(yearly[cols].round(3).to_string())


if __name__ == "__main__":
    main()
