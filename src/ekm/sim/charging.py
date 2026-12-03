"""Charging infrastructure for the simulator.

C1_city_public: City-operated Level 3 ports (D6) only, FIFO queue per site.
C2_depots: n depots from k-means on demand, snapped to City Green P sites, unlimited ports.
"""
from __future__ import annotations

import numpy as np
from sklearn.cluster import KMeans

from ..geo import chargers


def city_l3_sites():
    c = chargers()
    c = c[c.Level3_Charging_Ports > 0]
    return c[["x", "y"]].to_numpy(), c.Level3_Charging_Ports.to_numpy().astype(int), c.Location.tolist()


def green_p_sites():
    c = chargers()
    c = c[c.Type == "Green P"]
    return c[["x", "y"]].to_numpy(), c.Location.tolist()


def depots(origins_xy: np.ndarray, n: int, seed: int = 0):
    """k-means on request origins, each centre snapped to a distinct Green P site."""
    gp, names = green_p_sites()
    km = KMeans(n_clusters=n, n_init=4, random_state=seed).fit(origins_xy[:: max(1, len(origins_xy) // 50000)])
    used, out, nm = set(), [], []
    for c in km.cluster_centers_:
        order = np.argsort(np.hypot(gp[:, 0] - c[0], gp[:, 1] - c[1]))
        j = next(j for j in order if j not in used) if len(used) < len(gp) else order[0]
        used.add(j)
        out.append(gp[j])
        nm.append(names[j])
    return np.array(out), nm


class ChargerNetwork:
    """Sites with a finite (or unlimited) number of ports and FIFO queues."""

    def __init__(self, xy, ports, names):
        self.xy = np.asarray(xy, float)
        self.ports = np.asarray(ports, float)  # np.inf for unlimited
        self.names = names
        self.in_use = np.zeros(len(self.xy), int)
        self.queue = [[] for _ in range(len(self.xy))]

    def choose(self, vxy, travel_min_fn, charge_min_est):
        """Site minimising travel + expected queue wait for a vehicle at vxy."""
        d = np.hypot(self.xy[:, 0] - vxy[0], self.xy[:, 1] - vxy[1]) / 1000
        tmin = travel_min_fn(d)
        busy = self.in_use + np.array([len(q) for q in self.queue])
        over = np.maximum(0, busy - self.ports + 1)
        wait = np.where(np.isinf(self.ports), 0, over / np.maximum(self.ports, 1) * charge_min_est)
        return int(np.argmin(tmin + wait)), d
