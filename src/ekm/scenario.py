"""Build the simulation context and synthetic trips for a representative day."""
from __future__ import annotations

import pickle

import geopandas as gpd
import numpy as np
import pandas as pd

from . import config, demand, geo, ptc_summary, ptc_trips
from .paths import INTERIM, PROCESSED
from .sim.charging import city_l3_sites, depots
from .sim.core import Context
from .travel import TravelModel, calibrate, ward_distance_matrix


def ward_grid(cell=100.0):
    f = INTERIM / "ward_grid.npz"
    if f.exists():
        z = np.load(f)
        return float(z["x0"]), float(z["y0"]), float(z["cell"]), z["g"]
    w = geo.wards()
    x0, y0, x1, y1 = w.total_bounds
    nx, ny = int((x1 - x0) // cell) + 1, int((y1 - y0) // cell) + 1
    xx, yy = np.meshgrid(x0 + (np.arange(nx) + 0.5) * cell, y0 + (np.arange(ny) + 0.5) * cell)
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(xx.ravel(), yy.ravel()), crs=geo.CRS)
    j = gpd.sjoin(pts, w.reset_index()[["index", "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated()]
    g = j["index"].fillna(-1).to_numpy().astype(np.int16).reshape(ny, nx)
    np.savez(f, x0=x0, y0=y0, cell=cell, g=g)
    return x0, y0, cell, g


def daytype_of(date: str) -> str:
    return "weekend" if pd.Timestamp(date).day_of_week >= 5 else "weekday"


def month_internal(cfg) -> pd.DataFrame:
    f = INTERIM / f"toronto_internal_{cfg['month']}.parquet"
    if f.exists():
        return pd.read_parquet(f)
    m = ptc_trips.toronto_internal(ptc_trips.load_month(cfg["month"]))
    m.to_parquet(f)
    return m


def empty_speed_factor(date: str) -> float:
    d = ptc_summary.load()
    r = d[d.dt == date].iloc[0]
    v_enr = r.dist_enroute_routed / r.time_enroute
    v_trip = r.dist_ontrip_routed / r.time_ontrip
    return float(v_enr / v_trip)


def build(date: str, cfg=None, placement=None, esf=None) -> tuple[Context, pd.DataFrame, dict]:
    """Returns (context, OD rows for the simulated window, diagnostics)."""
    cfg = cfg or config.load()
    placement = placement or cfg["placement"]
    key = f"{date}_{placement}_{esf}"
    cache = INTERIM / f"context_{key}.pkl"
    if cache.exists():
        return pickle.loads(cache.read_bytes())
    w = geo.wards()
    codes = w.code.tolist()
    points = geo.points_by_ward(placement)
    mi = month_internal(cfg)
    mi["daytype"] = np.where(pd.to_datetime(mi.dt).dt.day_of_week >= 5, "weekend", "weekday")
    dt_type = daytype_of(date)
    same = mi[mi.daytype == dt_type]

    dist = ward_distance_matrix(points, cfg["ward_sample_points"])
    dist.to_csv(PROCESSED / f"ward_straight_km_{placement}.csv", index=False)
    esf_v = empty_speed_factor(date) if esf is None else esf
    tm, diag = calibrate(same, dist, esf_v)
    tm.save(f"travel_model_{dt_type}_{placement}.json")

    n_days = same.dt.nunique()
    exp = (same.groupby(["hour", "o"]).trips.sum() / n_days).unstack(fill_value=0).reindex(columns=codes, fill_value=0)
    exp = exp.reindex(range(24), fill_value=0).to_numpy()

    od = ptc_trips.window(ptc_trips.load_month(cfg["month"]), date, cfg["sim"]["start_hour"],
                          cfg["sim"]["report_from_hour"])
    # weighted centre of each ward's candidate points (where pickups are placed)
    ward_xy = np.array([points[c].mean(0) for c in codes])
    ward_points = {i: points[c] for i, c in enumerate(codes)}

    origins = np.vstack([points[c][np.random.default_rng(0).integers(0, len(points[c]), n)]
                         for c, n in od.groupby("o").trips.sum().items()])
    dxy, dnames = depots(origins, cfg["n_depots"])
    l3 = city_l3_sites()
    ctx = Context(tm=tm, ward_codes=codes, ward_grid=ward_grid(), ward_xy=ward_xy, expected_by_hour=exp,
                  depot_xy=dxy, l3=l3, ward_points=ward_points)
    diag.update({"date": date, "daytype": dt_type, "placement": placement, "depots": dnames,
                 "od_trips_window": int(od.trips.sum())})
    out = (ctx, od, diag)
    import os
    tmp = cache.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(pickle.dumps(out))
    os.replace(tmp, cache)
    return out


def trips_for(date, seed, cfg=None, placement=None, scale=1.0, esf=None):
    cfg = cfg or config.load()
    placement = placement or cfg["placement"]
    ctx, od, diag = build(date, cfg, placement, esf)
    pts = {c: ctx.ward_points[i] for i, c in enumerate(ctx.ward_codes)}
    t = demand.generate(od, date, pts, cfg["trip_cv"], seed, scale)
    return ctx, t, od, diag


if __name__ == "__main__":
    import sys, json
    cfg = config.load()
    date = sys.argv[1] if len(sys.argv) > 1 else cfg["rep_weekday"]
    ctx, t, od, diag = trips_for(date, 1, cfg)
    print(json.dumps(diag, indent=1, default=str))
    print(demand.check(t, od))
    t.to_parquet(INTERIM / f"trips_{date}.parquet")
    print(TravelModel.load(f"travel_model_{daytype_of(date)}_{cfg['placement']}.json"))
