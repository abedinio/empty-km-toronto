"""Travel-time/distance model calibrated on D3 (no routing engine).

road_km = circuity x straight_line_km
minutes = road_km / (speed_kmh[hour] x empty_speed_factor) x 60

* circuity: trip-weighted ratio sum(trips*distance_avg) / sum(trips*straight_line)
  over ward pairs, separately within-ward and between-ward. Straight-line is the
  mean distance between random address points of the two wards, which is exactly
  how synthetic trips are placed.
* speed_kmh[hour]: sum(distance*trips)/sum(duration*trips)*60 for the day type.
* empty_speed_factor: today's en-route km/h divided by on-trip km/h (D1, same day):
  human drivers' en-route legs are short, local and slow. Sensitivity: 1.0.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .paths import PROCESSED


@dataclass
class TravelModel:
    c_within: float
    c_between: float
    speed_kmh: list  # 24 values, by local hour
    empty_speed_factor: float = 1.0
    within_threshold_km: float = 2.0  # straight-line legs shorter than this use c_within

    def road_km(self, straight_km):
        s = np.asarray(straight_km, float)
        return np.where(s < self.within_threshold_km, self.c_within, self.c_between) * s

    def minutes(self, road_km, hour):
        v = np.asarray(self.speed_kmh)[np.asarray(hour, int) % 24] * self.empty_speed_factor
        return np.asarray(road_km) / v * 60.0

    def save(self, name="travel_model.json"):
        (PROCESSED / name).write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls, name="travel_model.json"):
        return cls(**json.loads((PROCESSED / name).read_text()))


def ward_distance_matrix(points: dict, n: int, seed: int = 0) -> pd.DataFrame:
    """Mean straight-line km between n random address points of each ward pair."""
    rng = np.random.default_rng(seed)
    codes = sorted(points)
    samp = {w: points[w][rng.choice(len(points[w]), n, replace=len(points[w]) < n)] for w in codes}
    rows = []
    for a in codes:
        for b in codes:
            pa, pb = samp[a], samp[b]
            dd = np.hypot(pa[:, None, 0] - pb[None, :, 0], pa[:, None, 1] - pb[None, :, 1]) / 1000
            if a == b:
                dd = dd[~np.eye(n, dtype=bool)]
            rows.append((a, b, dd.mean()))
    return pd.DataFrame(rows, columns=["o", "d", "straight_km"])


def calibrate(od: pd.DataFrame, dist: pd.DataFrame, empty_speed_factor: float) -> tuple[TravelModel, dict]:
    """od: Toronto-internal rows (o, d, hour, trips, distance_avg, duration_avg) for the day type."""
    od = od[(od.duration_avg > 0) & (od.distance_avg > 0)]
    m = od.merge(dist, on=["o", "d"])
    m["dk"] = m.distance_avg * m.trips
    m["sk"] = m.straight_km * m.trips
    within = m.o == m.d
    c_w = m.loc[within, "dk"].sum() / m.loc[within, "sk"].sum()
    c_b = m.loc[~within, "dk"].sum() / m.loc[~within, "sk"].sum()
    g = od.assign(dk=od.distance_avg * od.trips, tk=od.duration_avg * od.trips).groupby("hour")[["dk", "tk"]].sum()
    speed = (g.dk / g.tk * 60).reindex(range(24)).interpolate().bfill().ffill()
    # threshold between "within" and "between" geometry: mean within-ward straight-line distance
    thr = float(dist[dist.o == dist.d].straight_km.mean())
    tm = TravelModel(float(c_w), float(c_b), [float(v) for v in speed], float(empty_speed_factor), thr)
    diag = {"c_within": c_w, "c_between": c_b, "within_threshold_km": thr,
            "speed_min": float(speed.min()), "speed_max": float(speed.max()),
            "empty_speed_factor": empty_speed_factor}
    return tm, diag
