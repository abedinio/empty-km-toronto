"""Step 10: put today's system and the simulated robotaxi fleets on one footing.

The simulation serves Toronto-internal trips only. To compare like with like,
today's figures are scaled to that subset:
* internal share of on-trip vehicle time on the day = sum(trips*duration) for
  Toronto-internal OD rows / all rows (D3);
* today's internal-equivalent empty km = simulated on-trip km x today's ratio of
  empty routed km to on-trip reported km (D1, same day) -- the M2 basis,
  because synthetic on-trip km follow reported distances.
"""
from __future__ import annotations

import json
import sys

import pandas as pd

from . import config, ptc_summary, ptc_trips
from .paths import PROCESSED


def today(date: str, cfg) -> dict:
    d = ptc_summary.add_measures(ptc_summary.load())
    r = d[d.dt == date].iloc[0]
    m = ptc_trips.load_month(cfg["month"])
    day = m[m.dt.astype(str) == date]
    tt = (day.o_muni == "Toronto") & (day.d_muni == "Toronto")
    vt = day.trips * day.duration_avg
    internal_share_time = float(vt[tt].sum() / vt.sum())
    internal_share_trips = float(day.trips[tt].sum() / day.trips.sum())
    pk = pd.read_csv(PROCESSED / f"peak_supply_{cfg['month']}.csv", parse_dates=["dt"]).set_index("dt").loc[date]
    return {
        "date": date, "trips_all": int(r.reported_trips_started), "internal_share_trips": internal_share_trips,
        "internal_share_ontrip_time": internal_share_time, "active_vehicles": int(r.active_vehicles),
        "peak_vehicles_online": float(pk.peak_vehicles_online), "peak_hour": int(pk.peak_hour),
        "peak_vehicles_engaged": float(pk.peak_vehicles_engaged),
        "peak_online_internal_equiv": float(pk.peak_vehicles_online) * internal_share_time,
        "active_internal_equiv": float(r.active_vehicles) * internal_share_time,
        "M1_routed": float(r.M1_routed), "M2_mixed": float(r.M2_mixed), "M3_time": float(r.M3_time),
        "available_over_ontrip_reported": float(r.dist_available_routed / r.dist_ontrip_reported),
        "enroute_over_ontrip_reported": float(r.dist_enroute_routed / r.dist_ontrip_reported),
        "wait_mean_today": float(r.waittime_nonwav_avg),
        "routed_km_total": float(r.routed_total_km), "ontrip_reported_km": float(r.dist_ontrip_reported),
    }


def main(date=None):
    cfg = config.load()
    date = date or cfg["rep_weekday"]
    t = today(date, cfg)
    sz = pd.read_csv(PROCESSED / f"sizing_{date}.csv")
    ontrip = float(sz.km_ontrip.mean())
    t["internal_today_km"] = {
        "ontrip": ontrip,
        "available": ontrip * t["available_over_ontrip_reported"],
        "enroute": ontrip * t["enroute_over_ontrip_reported"],
    }
    tk = t["internal_today_km"]
    t["internal_today_km_total"] = sum(tk.values())
    rows = [{"scenario": "Today (human ride-hail, scaled to Toronto-internal trips)",
             "fleet": t["peak_online_internal_equiv"], "km_ontrip": tk["ontrip"],
             "km_enroute": tk["enroute"], "km_available": tk["available"], "km_rebalancing": 0,
             "km_to_depot": 0, "km_to_charger": 0, "km_total": t["internal_today_km_total"],
             "empty_share": (tk["available"] + tk["enroute"]) / t["internal_today_km_total"]}]
    for r in sz.itertuples():
        rows.append({"scenario": f"{r.policy} + {r.charging}", "fleet": r.fleet_needed, "km_ontrip": r.km_ontrip,
                     "km_enroute": r.km_enroute, "km_available": 0, "km_rebalancing": r.km_rebalancing,
                     "km_to_depot": r.km_to_depot, "km_to_charger": r.km_to_charger, "km_total": r.km_total,
                     "empty_share": r.empty_share})
    tab = pd.DataFrame(rows)
    tab["empty_km"] = tab.km_total - tab.km_ontrip
    base = tab.iloc[0]
    tab["empty_km_vs_today"] = tab.empty_km / base.empty_km - 1
    tab["vkt_vs_today"] = tab.km_total / base.km_total - 1
    tab["fleet_vs_today_peak"] = tab.fleet / base.fleet - 1
    tab.to_csv(PROCESSED / f"compare_{date}.csv", index=False)
    (PROCESSED / f"today_{date}.json").write_text(json.dumps(t, indent=1))
    print(json.dumps(t, indent=1))
    print(tab[["scenario", "fleet", "km_total", "empty_km", "empty_share", "empty_km_vs_today", "vkt_vs_today",
               "fleet_vs_today_peak"]].round(3).to_string())


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
