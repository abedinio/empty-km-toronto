"""Step 11: Chicago aggregation-bias test (City of Chicago TNP trips, D8).

Toronto's demand is only known as ward x ward x hour. Chicago publishes trips
with census-tract centroids and 15-minute start times, so we can run the same
simulator twice on one Chicago weekday:
  (a) fine:   tract centroid + ~200 m jitter, start = 15-min stamp + U(0,15)
  (b) coarse: aggregate to community area (77, ward-like) x hour, then
              regenerate trips exactly as Step 6 does for Toronto (uniform
              points in the community area, Gamma durations).
The ratio coarse/fine for fleet size and empty share is reported as an
uncertainty band for Toronto (not a correction). P1 park-in-place, no charging.
"""
from __future__ import annotations

import io
import json
import os
import pickle
import sys
from multiprocessing import Pool

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from . import config, demand
from .paths import INTERIM, PROCESSED, RAW
from .sim.core import Context, Simulator
from .sizing import params
from .travel import TravelModel

API = "https://data.cityofchicago.org/resource/6dvr-xwnh.csv"
CA_URL = "https://data.cityofchicago.org/resource/igwz-8jzy.geojson"
CRS = "EPSG:26916"  # UTM 16N, metres
DATE = "2025-09-16"  # Tuesday, same season as Toronto's September 2026 weekday
COLS = ("trip_start_timestamp,trip_seconds,trip_miles,pickup_census_tract,dropoff_census_tract,"
        "pickup_community_area,dropoff_community_area,pickup_centroid_latitude,pickup_centroid_longitude,"
        "dropoff_centroid_latitude,dropoff_centroid_longitude")


def fetch(date=DATE) -> pd.DataFrame:
    f = RAW / f"chicago_tnp_{date}.csv"
    if not f.exists():
        import time
        parts = []
        for h in range(3, 28):  # 03:00 on `date` to 03:59 next day, one hour per request (API is slow)
            a = pd.Timestamp(date) + pd.Timedelta(hours=h)
            b = a + pd.Timedelta(minutes=59, seconds=59)
            where = f"trip_start_timestamp between '{a:%Y-%m-%dT%H:%M:%S}' and '{b:%Y-%m-%dT%H:%M:%S}'"
            for attempt in range(5):
                try:
                    r = requests.get(API, params={"$select": COLS, "$where": where, "$limit": 60000}, timeout=600)
                    r.raise_for_status()
                    break
                except requests.RequestException as e:
                    print("retry", h, e, flush=True)
                    time.sleep(10 * (attempt + 1))
            else:
                raise RuntimeError(f"Chicago API failed for hour {h}")
            p = pd.read_csv(io.StringIO(r.text))
            assert len(p) < 60000, "hour window hit the row limit"
            parts.append(p)
            print("chicago hour", h, len(p), flush=True)
        pd.concat(parts).to_csv(f, index=False)
    if not (RAW / "chicago_community_areas.geojson").exists():
        body = requests.get(CA_URL, params={"$limit": 200}, timeout=300).content
        if b"FeatureCollection" not in body[:200]:
            raise RuntimeError(f"community areas download failed: {body[:120]!r}")
        (RAW / "chicago_community_areas.geojson").write_bytes(body)
    return pd.read_csv(f)


def prepare(date=DATE):
    cache = INTERIM / f"chicago_{date}.pkl"
    if cache.exists():
        return pickle.loads(cache.read_bytes())
    d = fetch(date).dropna(subset=["pickup_centroid_latitude", "dropoff_centroid_latitude",
                                   "pickup_community_area", "dropoff_community_area", "trip_seconds"])
    d = d[(d.trip_seconds > 60) & (d.trip_miles > 0.1)]
    o = gpd.GeoSeries(gpd.points_from_xy(d.pickup_centroid_longitude, d.pickup_centroid_latitude), crs=4326).to_crs(CRS)
    de = gpd.GeoSeries(gpd.points_from_xy(d.dropoff_centroid_longitude, d.dropoff_centroid_latitude),
                       crs=4326).to_crs(CRS)
    t0 = pd.Timestamp(date)
    d = d.assign(t15=(pd.to_datetime(d.trip_start_timestamp) - t0).dt.total_seconds().to_numpy() / 60,
                 ox=o.x.to_numpy(), oy=o.y.to_numpy(), dx=de.x.to_numpy(), dy=de.y.to_numpy(),
                 ontrip_min=d.trip_seconds / 60, ontrip_km=d.trip_miles * 1.609344,
                 o=d.pickup_community_area.astype(int).astype(str), d=d.dropoff_community_area.astype(int).astype(str))
    d["hour"] = (d.t15 // 60).astype(int) % 24

    # travel model from Chicago's own trips (tract-to-tract, distinct centroids)
    tr = d.dropna(subset=["pickup_census_tract", "dropoff_census_tract"])
    sl = np.hypot(tr.dx - tr.ox, tr.dy - tr.oy) / 1000
    ok = sl > 0.3
    c = float(tr.ontrip_km[ok].sum() / sl[ok].sum())
    g = d.groupby("hour")[["ontrip_km", "ontrip_min"]].sum()
    speed = (g.ontrip_km / g.ontrip_min * 60).reindex(range(24)).interpolate().bfill().ffill()
    tor = TravelModel.load(f"travel_model_weekday_{config.load()['placement']}.json")
    tm = TravelModel(c, c, [float(v) for v in speed], tor.empty_speed_factor, 0.0)

    ca = gpd.read_file(RAW / "chicago_community_areas.geojson").to_crs(CRS)
    key = "area_numbe" if "area_numbe" in ca else "area_num_1"
    ca["code"] = ca[key].astype(int).astype(str)
    rng = np.random.default_rng(0)
    pts = {}
    for _, r in ca.iterrows():
        minx, miny, maxx, maxy = r.geometry.bounds
        cand = np.column_stack([rng.uniform(minx, maxx, 40000), rng.uniform(miny, maxy, 40000)])
        inside = gpd.GeoSeries(gpd.points_from_xy(cand[:, 0], cand[:, 1]), crs=CRS).within(r.geometry).to_numpy()
        pts[r.code] = cand[inside][:5000]
    out = (d, tm, pts)
    cache.write_bytes(pickle.dumps(out))
    return out


def trips(grain: str, seed: int, date=DATE) -> pd.DataFrame:
    d, tm, pts = prepare(date)
    rng = np.random.default_rng(seed)
    if grain == "fine":
        t = pd.DataFrame({"t_request": d.t15 + rng.uniform(0, 15, len(d)),
                          "o_x": d.ox + rng.normal(0, 200, len(d)), "o_y": d.oy + rng.normal(0, 200, len(d)),
                          "d_x": d.dx + rng.normal(0, 200, len(d)), "d_y": d.dy + rng.normal(0, 200, len(d)),
                          "ontrip_min": d.ontrip_min, "ontrip_km": d.ontrip_km})
        return t.sort_values("t_request").reset_index(drop=True)
    d = d[d.o.isin(pts) & d.d.isin(pts)]
    od = d.assign(hr=(d.t15 // 60).astype(int)).groupby(["hr", "o", "d"]).agg(
        trips=("ontrip_min", "size"), duration_avg=("ontrip_min", "mean"), distance_avg=("ontrip_km", "mean")
    ).reset_index()
    od["t_local"] = pd.Timestamp(date) + pd.to_timedelta(od.hr, unit="h")
    od["hour"] = od.hr % 24
    od["waittime_avg"] = np.nan
    return demand.generate(od, date, pts, config.load()["trip_cv"], seed)


def _ctx(tm):
    return Context(tm=tm, ward_codes=[], ward_grid=(0.0, 0.0, 1.0, np.zeros((1, 1), int)),
                   ward_xy=np.zeros((0, 2)), expected_by_hour=np.zeros((24, 0)))


def _run(job):
    grain, n, seed = job
    _, tm, _ = prepare()
    f = INTERIM / f"chicago_trips_{grain}_{seed}.parquet"
    t = pd.read_parquet(f)
    cfg = config.load()
    m = Simulator(_ctx(tm), t, n, params(cfg, "P1_park", "C0_none"), seed=seed).run()
    m.pop("per_site_peak", None)
    return dict(m, grain=grain, seed=seed)


def main():
    cfg = config.load()
    d, tm, pts = prepare()
    print("chicago trips:", len(d), "circuity:", round(tm.c_within, 3), "speed range:",
          round(min(tm.speed_kmh), 1), round(max(tm.speed_kmh), 1))
    seeds = cfg["seeds"][:3]
    for g in ("fine", "coarse"):
        for s in seeds:
            f = INTERIM / f"chicago_trips_{g}_{s}.parquet"
            if not f.exists():
                trips(g, s).to_parquet(f)
    tw = cfg["sim"]["target_mean_wait_min"]
    rows, allruns = [], []
    with Pool(max(1, (os.cpu_count() or 2) - 1)) as pool:
        for g in ("fine", "coarse"):
            lo, hi = 2000, 16000
            res = {}

            def probe(n):
                r = pd.DataFrame(pool.map(_run, [(g, n, s) for s in seeds]))
                allruns.append(r.assign(fleet=n))
                res[n] = r
                return r.wait_mean.mean() <= tw and r.served_share.mean() >= cfg["sim"]["target_served"]

            if not probe(hi):
                raise RuntimeError("upper bound too small")
            while hi - lo > 100:
                mid = int(round((lo + hi) / 2 / 50) * 50)
                if probe(mid):
                    hi = mid
                else:
                    lo = mid
            r = res[hi]
            rows.append({"grain": g, "fleet_needed": hi, "empty_share": r.empty_share.mean(),
                         "wait_mean": r.wait_mean.mean(), "served_share": r.served_share.mean(),
                         "km_total": r.km_total.mean(), "km_enroute": r.km_enroute.mean(),
                         "trips": int(r.requests.mean())})
            print(json.dumps(rows[-1]), flush=True)
    out = pd.DataFrame(rows)
    f, c = out.set_index("grain").loc["fine"], out.set_index("grain").loc["coarse"]
    out["fleet_ratio_coarse_over_fine"] = c.fleet_needed / f.fleet_needed
    out["empty_share_ratio_coarse_over_fine"] = c.empty_share / f.empty_share
    out["circuity"] = tm.c_within
    out.to_csv(PROCESSED / "chicago_bias.csv", index=False)
    pd.concat(allruns).to_csv(PROCESSED / "chicago_runs.csv", index=False)
    print(out.round(3).to_string())


if __name__ == "__main__":
    main()
