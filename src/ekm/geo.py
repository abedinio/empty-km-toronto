"""Geography: wards (D4), address points (D5), City EV chargers (D6). All in EPSG:2952 (metres)."""
from __future__ import annotations

import json
from functools import lru_cache

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from .paths import PROCESSED, RAW

CRS = "EPSG:2952"


@lru_cache
def wards() -> gpd.GeoDataFrame:
    w = gpd.read_file(RAW / "city-wards-2952.geojson").to_crs(CRS)
    w["code"] = w.AREA_SHORT_CODE.astype(str).str.zfill(2)
    w["label"] = w.code + " - " + w.AREA_NAME
    w = w[["code", "label", "AREA_NAME", "geometry"]].sort_values("code").reset_index(drop=True)
    w["area_km2"] = w.geometry.area / 1e6
    return w


# Community council of each ward (fixed by the 2018 25-ward model).
COUNCIL = {
    "Etobicoke York": ["01", "02", "03", "05", "07"],
    "North York": ["06", "08", "15", "16", "17", "18"],
    "Toronto and East York": ["04", "09", "10", "11", "12", "13", "14", "19"],
    "Scarborough": ["20", "21", "22", "23", "24", "25"],
}
WARD_COUNCIL = {w: c for c, ws in COUNCIL.items() for w in ws}


@lru_cache
def address_points() -> pd.DataFrame:
    """x, y (EPSG:2952) and ward code for every municipal address point."""
    cache = PROCESSED.parent / "interim" / "address_points.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    a = pd.read_csv(RAW / "address-points-2952.csv", usecols=["WARD", "geometry"], dtype={"WARD": str})
    xy = a.geometry.str.extract(r"\[\[\s*([-\d.]+),\s*([-\d.]+)\]\]").astype(float)
    out = pd.DataFrame({"x": xy[0], "y": xy[1], "ward": a.WARD.str.zfill(2)}).dropna()
    out = out[out.ward.isin(wards().code)]
    out.to_parquet(cache)
    return out


def points_by_ward(placement: str = "address_points", n_uniform: int = 20000, seed: int = 0) -> dict:
    """Candidate pickup/drop-off points per ward code -> (n,2) array."""
    if placement == "address_points":
        ap = address_points()
        return {w: g[["x", "y"]].to_numpy() for w, g in ap.groupby("ward")}
    rng = np.random.default_rng(seed)
    out = {}
    for _, r in wards().iterrows():
        minx, miny, maxx, maxy = r.geometry.bounds
        pts = []
        while len(pts) < n_uniform:
            cand = np.column_stack([rng.uniform(minx, maxx, 4 * n_uniform), rng.uniform(miny, maxy, 4 * n_uniform)])
            keep = gpd.GeoSeries(gpd.points_from_xy(cand[:, 0], cand[:, 1])).within(r.geometry).to_numpy()
            pts.extend(cand[keep].tolist())
        out[r.code] = np.array(pts[:n_uniform])
    return out


def ward_of(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Ward code of each point (or '' if outside)."""
    w = wards()
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(x, y), crs=CRS)
    j = gpd.sjoin(pts, w[["code", "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated()]
    return j["code"].fillna("").to_numpy()


@lru_cache
def chargers() -> pd.DataFrame:
    c = pd.read_csv(RAW / "ev-chargers-2952.csv")
    xy = c.geometry.apply(lambda g: json.loads(g)["coordinates"][0])
    c["x"] = xy.str[0]
    c["y"] = xy.str[1]
    c["ward"] = ward_of(c.x.to_numpy(), c.y.to_numpy())
    return c.drop(columns=["geometry", "_id"], errors="ignore")


def charger_summary() -> dict:
    c = chargers()
    return {"sites": int(len(c)), "l2_ports": int(c.Level2_Charging_Ports.sum()),
            "l3_ports": int(c.Level3_Charging_Ports.sum()),
            "l3_sites": int((c.Level3_Charging_Ports > 0).sum()),
            "green_p_sites": int((c.Type == "Green P").sum())}


def ward_label_map() -> dict:
    w = wards()
    return dict(zip(w.label, w.code))


if __name__ == "__main__":
    print(wards()[["code", "label", "area_km2"]])
    print(len(address_points()), address_points().ward.value_counts().describe())
    print(charger_summary())
