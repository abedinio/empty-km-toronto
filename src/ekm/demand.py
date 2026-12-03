"""Synthetic individual trips from ward x ward x hour counts (Step 6).

Each (hour, o_ward, d_ward) row with `trips` completed trips becomes `trips`
requests: request time = hour + U(0,60) min; pickup/drop-off = random address
point in the ward; on-trip minutes ~ Gamma(mean=duration_avg, CV=trip_cv);
on-trip km = minutes x the cell's average speed (distance_avg/duration_avg), so
on-trip VKT stays faithful to the data. Times are minutes from 00:00 of the
simulated date. Pooled trips are treated as separate trips (MVP).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def generate(od: pd.DataFrame, date: str, points: dict, trip_cv: float, seed: int,
             scale: float = 1.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    od = od.reset_index(drop=True)
    n = od.trips.to_numpy()
    if scale != 1.0:  # induced-demand scaling, stochastic rounding per cell
        x = n * scale
        n = np.floor(x).astype(int) + (rng.random(len(x)) < x - np.floor(x))
    idx = np.repeat(np.arange(len(od)), n)
    r = od.iloc[idx]
    base = (r.t_local - pd.Timestamp(date)).dt.total_seconds().to_numpy() / 60.0
    t_req = base + rng.uniform(0, 60, len(r))

    o = np.empty((len(r), 2))
    d = np.empty((len(r), 2))
    ow, dw = r.o.to_numpy(), r.d.to_numpy()
    for w, pts in points.items():
        m = ow == w
        o[m] = pts[rng.integers(0, len(pts), m.sum())]
        m = dw == w
        d[m] = pts[rng.integers(0, len(pts), m.sum())]

    mean = np.maximum(r.duration_avg.to_numpy(), 1.0)
    k = 1.0 / trip_cv**2  # gamma shape for the CV
    dur = rng.gamma(k, mean / k)
    speed = np.where(r.duration_avg > 0, r.distance_avg / np.maximum(r.duration_avg, 1e-6), 0.0)  # km/min
    trips = pd.DataFrame({
        "t_request": t_req, "o_x": o[:, 0], "o_y": o[:, 1], "d_x": d[:, 0], "d_y": d[:, 1],
        "ontrip_min": dur, "ontrip_km": dur * speed, "o_ward": ow, "d_ward": dw,
        "hour": r.hour.to_numpy(), "wait_today": r.waittime_avg.to_numpy(),
    }).sort_values("t_request").reset_index(drop=True)
    trips.insert(0, "trip_id", np.arange(len(trips)))
    return trips


def check(trips: pd.DataFrame, od: pd.DataFrame) -> dict:
    """Counts per (o,d,hour) equal input; on-trip km within tolerance of sum(distance_avg*trips)."""
    a = trips.groupby(["o_ward", "d_ward", "hour"]).size()
    b = od.groupby(["o", "d", "hour"]).trips.sum()
    b.index.names = a.index.names
    b = b[b > 0]
    counts_equal = a.sort_index().equals(b.astype(a.dtype).sort_index())
    km_gen = trips.ontrip_km.sum()
    km_d3 = (od.distance_avg * od.trips).sum()
    return {"counts_equal": bool(counts_equal), "ontrip_km_generated": float(km_gen),
            "ontrip_km_d3": float(km_d3), "ontrip_km_ratio": float(km_gen / km_d3), "n_trips": int(len(trips))}
