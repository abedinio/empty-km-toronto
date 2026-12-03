"""Step 12: congestion context -- ride-hail and robotaxi VKT as a rough share of road traffic, by ward.

Road traffic per ward is *estimated*, not measured:
  VKT_ward = sum over road classes of (mean weekday daily volume on counted segments of that class)
             x (centreline km of that class in the ward)
using midblock counts from 2022 on (D7) joined to the Toronto Centreline for road class.
Class means are ward-level where a class has >= MIN_COUNTS counts in the ward, otherwise citywide.
Counts cover a sample of roads over several years, are directional or two-way depending on the
count, and expressways are thinly counted: treat the result as an order of magnitude, not a measurement.
"""
from __future__ import annotations

import json

import geopandas as gpd
import numpy as np
import pandas as pd

from . import config
from .geo import CRS, wards
from .paths import PROCESSED, RAW
from .sim.core import KM_CATS

CLASSES = {"Expressway": "Expressway", "Expressway Ramp": "Expressway", "Major Arterial": "Major arterial",
           "Major Arterial Ramp": "Major arterial", "Minor Arterial": "Minor arterial",
           "Minor Arterial Ramp": "Minor arterial", "Collector": "Collector", "Collector Ramp": "Collector",
           "Local": "Local", "Access Road": "Local"}
MIN_COUNTS = 5


def road_network():
    c = gpd.read_file(RAW / "centreline-2952.gpkg", columns=["CENTRELINE_ID", "FEATURE_CODE_DESC"]).to_crs(CRS)
    c["cls"] = c.FEATURE_CODE_DESC.map(CLASSES)
    c = c[c.cls.notna()].copy()
    c["km"] = c.geometry.length / 1000
    pts = gpd.GeoDataFrame(c[["CENTRELINE_ID"]], geometry=c.geometry.interpolate(0.5, normalized=True), crs=CRS)
    w = wards()
    j = gpd.sjoin(pts, w[["code", "geometry"]], how="left", predicate="within")
    c["ward"] = j[~j.index.duplicated()]["code"].to_numpy()
    return c[c.ward.notna()]


def main():
    cfg = config.load()
    wd = cfg["rep_weekday"]
    net = road_network()
    cnt = pd.read_csv(RAW / "svc_most_recent_summary_data.csv")
    cnt = cnt[pd.to_datetime(cnt.latest_count_date_start).dt.year >= 2022]
    cnt = cnt.merge(net[["CENTRELINE_ID", "cls", "ward"]], left_on="centreline_id", right_on="CENTRELINE_ID")
    cnt = cnt[cnt.avg_weekday_daily_vol.notna()]
    city_mean = cnt.groupby("cls").avg_weekday_daily_vol.agg(["mean", "size"])
    ward_mean = cnt.groupby(["ward", "cls"]).avg_weekday_daily_vol.agg(["mean", "size"])
    km = net.groupby(["ward", "cls"]).km.sum().rename("road_km").reset_index()

    def vol(r):
        k = (r.ward, r.cls)
        if k in ward_mean.index and ward_mean.loc[k, "size"] >= MIN_COUNTS:
            return ward_mean.loc[k, "mean"], "ward"
        if r.cls in city_mean.index:
            return city_mean.loc[r.cls, "mean"], "city"
        return np.nan, "none"

    km[["mean_vol", "vol_source"]] = km.apply(lambda r: pd.Series(vol(r)), axis=1)
    km["vkt"] = km.road_km * km.mean_vol
    km.to_csv(PROCESSED / "context_ward_class.csv", index=False)
    wv = km.groupby("ward").agg(road_km=("road_km", "sum"), est_vkt=("vkt", "sum")).reset_index()

    # simulated robotaxi VKT by ward (rebalancing + depot charging): empty legs by destination ward
    # (ekm.wardmap), on-trip km split half to pickup ward, half to drop-off ward
    emp = pd.read_csv(PROCESSED / f"ward_empty_km_{wd}.csv", dtype={"code": str})
    tf = sorted((PROCESSED.parent / "interim" / "trips").glob(f"trips_{wd}_1_{cfg['placement']}_1.0_None_*.parquet"))[0]
    t = pd.read_parquet(tf)
    t = t[(t.t_request >= 240) & (t.t_request < 1680)]
    on = (t.groupby("o_ward").ontrip_km.sum().mul(0.5).add(t.groupby("d_ward").ontrip_km.sum().mul(0.5), fill_value=0))
    sim = emp.set_index("code").empty_km.add(on, fill_value=0).rename("robotaxi_vkt")
    cmp_ = pd.read_csv(PROCESSED / f"compare_{wd}.csv")
    today = json.loads((PROCESSED / f"today_{wd}.json").read_text())
    p2c2 = cmp_[cmp_.scenario == "P2_rebalance + C2_depots"].iloc[0]
    sim = sim * (p2c2.km_total / sim.sum())          # rescale to the sized fleet's mean daily VKT
    share = sim / sim.sum()
    out = wv.set_index("ward").join(sim)
    out["ridehail_today_vkt"] = share * today["routed_km_total"]   # all ride-hail, routed km in Toronto (D1)
    out["ridehail_internal_today_vkt"] = share * cmp_.iloc[0].km_total
    out["share_today_all"] = out.ridehail_today_vkt / out.est_vkt
    out["share_today_internal"] = out.ridehail_internal_today_vkt / out.est_vkt
    out["share_robotaxi"] = out.robotaxi_vkt / out.est_vkt
    out = out.reset_index().rename(columns={"ward": "code"}).merge(wards()[["code", "label"]], on="code")
    out.to_csv(PROCESSED / f"context_{wd}.csv", index=False)
    tot = {"est_vkt_city": float(out.est_vkt.sum()), "ridehail_today_routed": today["routed_km_total"],
           "robotaxi_vkt": float(p2c2.km_total), "ridehail_internal_today": float(cmp_.iloc[0].km_total),
           "counts_used": int(len(cnt)), "counts_by_class": city_mean["size"].astype(int).to_dict(),
           "mean_vol_by_class": city_mean["mean"].round(0).to_dict(),
           "road_km_by_class": net.groupby("cls").km.sum().round(0).to_dict()}
    tot["share_today_all"] = tot["ridehail_today_routed"] / tot["est_vkt_city"]
    tot["share_robotaxi"] = tot["robotaxi_vkt"] / tot["est_vkt_city"]
    tot["share_internal_today"] = tot["ridehail_internal_today"] / tot["est_vkt_city"]
    (PROCESSED / f"context_{wd}.json").write_text(json.dumps(tot, indent=1))
    print(json.dumps(tot, indent=1))
    print(out[["label", "road_km", "est_vkt", "share_today_all", "share_robotaxi"]].sort_values(
        "share_today_all", ascending=False).round(3).to_string())


if __name__ == "__main__":
    main()
