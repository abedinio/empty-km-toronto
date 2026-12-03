"""Batch-synchronous fleet simulator for a centrally dispatched robotaxi fleet.

Time advances in dispatch batches of `batch_seconds`. Between batches,
vehicles finish legs whose end time has passed. A served request is a fixed
sequence of known duration (en route -> board -> on trip), so a vehicle's next
free time and position are set when it is assigned.

Vehicle states: IDLE, BUSY (en route / boarding / on trip), REBAL (P2),
TO_DEPOT (P3), TO_CHG, QUEUED, CHARGING. Empty legs of REBAL and TO_DEPOT
vehicles can be interrupted by a dispatch; only the km actually driven count.

Times are minutes from 00:00 of the simulated date; positions in EPSG:2952 m.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..travel import TravelModel
from . import dispatch as dsp
from . import rebalance as rb
from .charging import ChargerNetwork

IDLE, BUSY, REBAL, TO_DEPOT, TO_CHG, QUEUED, CHARGING = range(7)
STATE_NAMES = ["idle", "busy", "rebalancing", "to_depot", "to_charger", "queued", "charging"]
KM_CATS = ["ontrip", "enroute", "rebalancing", "to_depot", "to_charger"]


@dataclass
class SimParams:
    batch_seconds: float = 30
    max_wait_min: float = 15
    max_pickup_min: float = 15
    board_min: float = 1
    dispatch: str = "greedy"
    policy: str = "P1_park"          # P1_park | P2_rebalance | P3_depot
    charging: str = "C0_none"        # C0_none | C1_city_public | C2_depots
    rebalance_every_min: float = 5
    rebalance_horizon_min: float = 30
    idle_to_depot_min: float = 20
    usable_km: float = 350
    kwh_per_km: float = 0.19
    charge_kw: float = 100
    soc_min: float = 0.2
    soc_target: float = 0.8
    soc_init: tuple = (0.25, 0.8)
    start_min: float = 180           # 03:00
    report_from_min: float = 240     # 04:00
    report_to_min: float = 1680      # 04:00 next day
    reserve_km: float = 15           # never accept a trip that leaves less range than this


@dataclass
class Context:
    """Everything the simulator needs that does not change between runs."""
    tm: TravelModel
    ward_codes: list
    ward_grid: tuple                 # (x0, y0, cell_m, int16 array of ward index or -1)
    ward_xy: np.ndarray              # demand-weighted ward centres (W,2)
    expected_by_hour: np.ndarray     # (24, W) expected requests per hour by origin ward
    depot_xy: np.ndarray | None = None
    l3: tuple | None = None          # (xy, ports, names)
    ward_points: dict = field(default_factory=dict)  # ward index -> (n,2) candidate points


def ward_index(ctx: Context, x, y):
    x0, y0, cell, g = ctx.ward_grid
    i = ((np.asarray(y) - y0) // cell).astype(int)
    j = ((np.asarray(x) - x0) // cell).astype(int)
    ok = (i >= 0) & (i < g.shape[0]) & (j >= 0) & (j < g.shape[1])
    out = np.full(np.shape(x), -1, int)
    out[ok] = g[i[ok], j[ok]]
    return out


class Simulator:
    def __init__(self, ctx: Context, trips: pd.DataFrame, n_vehicles: int, p: SimParams, seed: int = 0):
        self.ctx, self.p, self.N = ctx, p, int(n_vehicles)
        self.rng = np.random.default_rng(seed)
        t = trips[trips.t_request >= p.start_min].sort_values("t_request").reset_index(drop=True)
        self.trips = t
        self.req_t = t.t_request.to_numpy()
        self.req_o = t[["o_x", "o_y"]].to_numpy()
        self.req_d = t[["d_x", "d_y"]].to_numpy()
        self.req_ontrip_min = t.ontrip_min.to_numpy()
        self.req_ontrip_km = t.ontrip_km.to_numpy()
        R = len(t)
        self.wait = np.full(R, np.nan)          # request -> vehicle arrival (min)
        self.served = np.zeros(R, bool)

        # initial placement: proportional to 03:00-06:00 demand
        early = self.req_o[(self.req_t >= 180) & (self.req_t < 360)]
        if len(early) == 0:
            early = self.req_o
        pos = early[self.rng.integers(0, len(early), self.N)] + self.rng.normal(0, 150, (self.N, 2))
        self.x, self.y = pos[:, 0].copy(), pos[:, 1].copy()
        self.sx, self.sy = self.x.copy(), self.y.copy()        # leg start (for interpolation)
        self.t_leg0 = np.full(self.N, p.start_min)
        self.leg_km = np.zeros(self.N)
        self.leg_cat = np.full(self.N, -1)
        self.state = np.full(self.N, IDLE, np.int8)
        self.t_free = np.full(self.N, p.start_min)
        self.t_pickup = np.full(self.N, -1.0)
        self.idle_since = np.full(self.N, p.start_min)
        self.at_depot = np.zeros(self.N, bool)
        self.charge_site = np.full(self.N, -1)
        self.soc_km = self.rng.uniform(*p.soc_init, self.N) * p.usable_km
        self.busy_min = np.zeros(self.N)                       # on-trip + boarding minutes (in window)

        self.km_events = []      # (t, cat_index, km) arrays
        self.state_log = []      # (t, counts by state, enroute, ontrip)
        self.energy_kwh = 0.0
        self.charge_events = []  # (t_start, t_end, site, kwh, queue_min)

        self.net = None
        if p.charging == "C2_depots":
            self.net = ChargerNetwork(ctx.depot_xy, np.full(len(ctx.depot_xy), np.inf),
                                      [f"depot{i}" for i in range(len(ctx.depot_xy))])
        elif p.charging == "C1_city_public":
            xy, ports, names = ctx.l3
            self.net = ChargerNetwork(xy, ports, names)
        self.queue_t0 = np.zeros(self.N)

    # ---------------------------------------------------------------- helpers
    def _km(self, t, cat, km):
        if np.size(km):
            km = np.atleast_1d(np.asarray(km, float))
            self.km_events.append((np.full(km.size, t, float), np.full(km.size, cat), km))

    def _ward_km(self, t, cat, x, y, km):
        """Empty km attributed to the ward of the leg's destination (for maps; not in metrics)."""
        if not self.ctx.ward_codes or not (self.p.report_from_min <= t < self.p.report_to_min):
            return
        w = ward_index(self.ctx, np.atleast_1d(x), np.atleast_1d(y))
        km = np.atleast_1d(np.asarray(km, float))
        if not hasattr(self, "ward_km"):
            self.ward_km = np.zeros((len(self.ctx.ward_codes), len(KM_CATS)))
        ok = w >= 0
        np.add.at(self.ward_km, (w[ok], np.full(ok.sum(), cat)), km[ok])

    def _hour(self, t):
        return int(t // 60) % 24

    def _drive_min(self, km, t):
        return self.ctx.tm.minutes(km, self._hour(t))

    def _road_km(self, x0, y0, x1, y1):
        return self.ctx.tm.road_km(np.hypot(x1 - x0, y1 - y0) / 1000.0)

    def _start_empty_leg(self, v, tx, ty, t, state, cat):
        km = self._road_km(self.x[v], self.y[v], tx, ty)
        self.sx[v], self.sy[v] = self.x[v], self.y[v]
        self.x[v], self.y[v] = tx, ty
        self.t_leg0[v] = t
        self.t_free[v] = t + self._drive_min(km, t)
        self.leg_km[v] = km
        self.leg_cat[v] = cat
        self.state[v] = state
        self.soc_km[v] -= km
        self._km(t, cat, km)
        self._ward_km(t, cat, tx, ty, km)

    def _current_xy(self, v, t):
        """Position now; interpolates moving empty legs."""
        x, y = self.x[v].copy(), self.y[v].copy()
        mv = np.isin(self.state[v], (REBAL, TO_DEPOT))
        if mv.any():
            vv = v[mv]
            dur = np.maximum(self.t_free[vv] - self.t_leg0[vv], 1e-9)
            f = np.clip((t - self.t_leg0[vv]) / dur, 0, 1)
            x[mv] = self.sx[vv] + f * (self.x[vv] - self.sx[vv])
            y[mv] = self.sy[vv] + f * (self.y[vv] - self.sy[vv])
        return x, y

    # --------------------------------------------------------------- charging
    def _send_to_charge(self, t):
        p = self.p
        need = np.flatnonzero((self.state == IDLE) & (self.soc_km < p.soc_min * p.usable_km))
        for v in need:
            est = (p.soc_target * p.usable_km - self.soc_km[v]) * p.kwh_per_km / p.charge_kw * 60
            s, d = self.net.choose((self.x[v], self.y[v]), lambda dk: self.ctx.tm.minutes(self.ctx.tm.road_km(dk),
                                                                                    self._hour(t)), est)
            self.charge_site[v] = s
            self._start_empty_leg(v, self.net.xy[s, 0], self.net.xy[s, 1], t, TO_CHG, 4)
            self.at_depot[v] = False

    def _begin_charge(self, v, t, queue_min=0.0):
        p = self.p
        s = self.charge_site[v]
        kwh = max(0.0, (p.soc_target * p.usable_km - self.soc_km[v]) * p.kwh_per_km)
        dur = kwh / p.charge_kw * 60
        self.net.in_use[s] += 1
        self.state[v] = CHARGING
        self.t_free[v] = t + dur
        self.energy_kwh += kwh
        self.charge_events.append((t, t + dur, s, kwh, queue_min))
        self.soc_km[v] = max(self.soc_km[v], p.soc_target * p.usable_km)

    def _charging_step(self, t):
        p = self.p
        # arrivals at charger
        for v in np.flatnonzero((self.state == TO_CHG) & (self.t_free <= t)):
            s = self.charge_site[v]
            if self.net.in_use[s] < self.net.ports[s]:
                self._begin_charge(v, self.t_free[v])
            else:
                self.state[v] = QUEUED
                self.queue_t0[v] = self.t_free[v]
                self.net.queue[s].append(v)
        # finished charging -> idle at site; next in queue starts
        for v in np.flatnonzero((self.state == CHARGING) & (self.t_free <= t)):
            s = self.charge_site[v]
            self.net.in_use[s] -= 1
            self.state[v] = IDLE
            self.idle_since[v] = self.t_free[v]
            self.at_depot[v] = p.charging == "C2_depots"
            if self.net.queue[s]:
                w = self.net.queue[s].pop(0)
                self._begin_charge(w, self.t_free[v], self.t_free[v] - self.queue_t0[w])

    # ---------------------------------------------------------------- policies
    def _rebalance(self, t):
        p, ctx = self.p, self.ctx
        idle = np.flatnonzero(self.state == IDLE)
        reb = np.flatnonzero(self.state == REBAL)
        if len(idle) == 0:
            return
        w_idle = ward_index(ctx, self.x[idle], self.y[idle])
        w_reb = ward_index(ctx, self.x[reb], self.y[reb])   # count incoming at destination
        h0 = self._hour(t)
        frac = (t % 60) / 60
        rate = (1 - frac) * ctx.expected_by_hour[h0] + frac * ctx.expected_by_hour[(h0 + 1) % 24]
        expected = rate * p.rebalance_horizon_min / 60
        expected = np.maximum(0, expected - np.bincount(w_reb[w_reb >= 0], minlength=len(expected)))
        max_km = ctx.tm.speed_kmh[h0] * ctx.tm.empty_speed_factor * p.max_pickup_min / 60 / ctx.tm.c_between
        moves = rb.plan(w_idle, np.column_stack([self.x[idle], self.y[idle]]), expected, ctx.ward_xy,
                        max_km * 1.0, self.rng)
        for vi, w in moves:
            v = idle[vi]
            pts = ctx.ward_points[w]
            tx, ty = pts[self.rng.integers(len(pts))]
            self._start_empty_leg(v, tx, ty, t, REBAL, 2)

    def _to_depot(self, t):
        p = self.p
        cand = np.flatnonzero((self.state == IDLE) & ~self.at_depot & (t - self.idle_since >= p.idle_to_depot_min))
        if len(cand) == 0:
            return
        dxy = self.ctx.depot_xy
        for v in cand:
            d = np.hypot(dxy[:, 0] - self.x[v], dxy[:, 1] - self.y[v])
            j = int(np.argmin(d))
            if d[j] < 200:
                self.at_depot[v] = True
                continue
            self._start_empty_leg(v, dxy[j, 0], dxy[j, 1], t, TO_DEPOT, 3)

    # -------------------------------------------------------------------- run
    def run(self) -> dict:
        p = self.p
        dt = p.batch_seconds / 60
        t = p.start_min
        t_end = p.report_to_min + p.max_wait_min + 1
        nxt = 0
        waiting: list[int] = []
        next_rebal = t
        R = len(self.req_t)
        while t <= t_end:
            # 1. legs that ended
            done = (self.t_free <= t) & np.isin(self.state, (BUSY, REBAL, TO_DEPOT))
            if done.any():
                v = np.flatnonzero(done)
                self.idle_since[v] = self.t_free[v]
                self.at_depot[v] = self.state[v] == TO_DEPOT
                self.state[v] = IDLE
            if self.net is not None:
                self._charging_step(t)
            # 2. new requests, expiries
            while nxt < R and self.req_t[nxt] <= t:
                waiting.append(nxt)
                nxt += 1
            waiting = [r for r in waiting if t - self.req_t[r] <= p.max_wait_min]
            # 3. charging decisions before dispatch
            if self.net is not None:
                self._send_to_charge(t)
            # 4. dispatch
            if waiting:
                self._dispatch(t, waiting)
                waiting = [r for r in waiting if not self.served[r]]
            # 5. idle policies
            if p.policy == "P2_rebalance" and t >= next_rebal:
                self._rebalance(t)
                next_rebal = t + p.rebalance_every_min
            elif p.policy == "P3_depot":
                self._to_depot(t)
            # 6. log
            if int(round(t / dt)) % 10 == 0:  # every 5 min at 30 s batches
                cnt = np.bincount(self.state, minlength=7)
                busy = self.state == BUSY
                enr = int((busy & (self.t_pickup > t)).sum())
                self.state_log.append((t, *cnt, enr, int(busy.sum()) - enr))
            t += dt
        return self.metrics()

    def _dispatch(self, t, waiting):
        p = self.p
        avail = np.isin(self.state, (IDLE, REBAL, TO_DEPOT))
        if self.net is not None:
            avail &= self.soc_km > p.reserve_km
        vids = np.flatnonzero(avail)
        if len(vids) == 0:
            return
        vx, vy = self._current_xy(vids, t)
        req = np.array(waiting)
        hour = self._hour(t)
        tm = self.ctx.tm

        def pm(dkm):
            return tm.minutes(tm.road_km(dkm), hour)

        fn = dsp.hungarian if p.dispatch == "hungarian" else dsp.greedy
        pairs = fn(self.req_o[req], np.column_stack([vx, vy]), pm, p.max_pickup_min)
        if not pairs:
            return
        ri = np.array([a for a, _, _ in pairs])
        vi = np.array([b for _, b, _ in pairs])
        pmin = np.array([c for _, _, c in pairs])
        r = req[ri]
        v = vids[vi]
        px, py = vx[vi], vy[vi]
        pk_km = tm.road_km(np.hypot(self.req_o[r, 0] - px, self.req_o[r, 1] - py) / 1000)
        # SOC feasibility (only matters with charging enabled)
        if self.net is not None:
            ok = self.soc_km[v] - pk_km - self.req_ontrip_km[r] >= p.reserve_km
            r, v, pmin, pk_km, px, py = r[ok], v[ok], pmin[ok], pk_km[ok], px[ok], py[ok]
        # refund the undriven part of interrupted empty legs
        mv = np.isin(self.state[v], (REBAL, TO_DEPOT))
        if mv.any():
            vv = v[mv]
            dur = np.maximum(self.t_free[vv] - self.t_leg0[vv], 1e-9)
            f = np.clip((t - self.t_leg0[vv]) / dur, 0, 1)
            refund = (1 - f) * self.leg_km[vv]
            for cat in (2, 3):
                m = self.leg_cat[vv] == cat
                if m.any():
                    self._km(t, cat, -refund[m])
            self.soc_km[vv] += refund
        tp = t + pmin
        self.wait[r] = tp - self.req_t[r]
        self.served[r] = True
        self.state[v] = BUSY
        self.t_pickup[v] = tp
        self.t_free[v] = tp + p.board_min + self.req_ontrip_min[r]
        self.x[v], self.y[v] = self.req_d[r, 0], self.req_d[r, 1]
        self.soc_km[v] -= pk_km + self.req_ontrip_km[r]
        self.at_depot[v] = False
        in_win = (self.req_t[r] >= p.report_from_min) & (self.req_t[r] < p.report_to_min)
        self.busy_min[v] += np.where(in_win, p.board_min + self.req_ontrip_min[r], 0)
        self._km(t, 1, pk_km)
        self._km(t, 0, self.req_ontrip_km[r])
        self._ward_km(t, 1, self.req_o[r, 0], self.req_o[r, 1], pk_km)

    # ---------------------------------------------------------------- metrics
    def metrics(self) -> dict:
        p = self.p
        win = (self.req_t >= p.report_from_min) & (self.req_t < p.report_to_min)
        n_req = int(win.sum())
        served = self.served & win
        w = self.wait[served]
        if self.km_events:
            tt = np.concatenate([e[0] for e in self.km_events])
            cc = np.concatenate([e[1] for e in self.km_events])
            kk = np.concatenate([e[2] for e in self.km_events])
            m = (tt >= p.report_from_min) & (tt < p.report_to_min)
            km = {c: float(kk[m & (cc == i)].sum()) for i, c in enumerate(KM_CATS)}
        else:
            km = {c: 0.0 for c in KM_CATS}
        total = sum(km.values())
        empty = total - km["ontrip"]
        p1 = km["rebalancing"] + km["to_depot"] + km["to_charger"]
        log = pd.DataFrame(self.state_log, columns=["t", *STATE_NAMES, "enroute", "ontrip"])
        lw = log[(log.t >= p.report_from_min) & (log.t < p.report_to_min)]
        out = {
            "fleet": self.N, "policy": p.policy, "charging": p.charging, "dispatch": p.dispatch,
            "requests": n_req, "served": int(served.sum()), "served_share": served.sum() / max(n_req, 1),
            "wait_mean": float(np.mean(w)) if len(w) else np.nan,
            "wait_p50": float(np.percentile(w, 50)) if len(w) else np.nan,
            "wait_p90": float(np.percentile(w, 90)) if len(w) else np.nan,
            **{f"km_{k}": v for k, v in km.items()}, "km_total": total, "km_empty": empty,
            "empty_share": empty / total if total else np.nan,
            "period1_share": p1 / total if total else np.nan,
            "period2_share": km["enroute"] / total if total else np.nan,
            "utilization": float(self.busy_min.sum() / (self.N * (p.report_to_min - p.report_from_min))),
            "km_per_vehicle": total / self.N,
            "peak_busy": int(lw.busy.max()) if len(lw) else 0,
            "energy_kwh": total * p.kwh_per_km,
            "energy_charged_kwh": float(self.energy_kwh),
        }
        if self.net is not None and self.charge_events:
            ce = pd.DataFrame(self.charge_events, columns=["t0", "t1", "site", "kwh", "queue_min"])
            grid = np.arange(p.report_from_min, p.report_to_min, 1.0)
            conc = ((ce.t0.to_numpy()[None, :] <= grid[:, None]) & (ce.t1.to_numpy()[None, :] > grid[:, None])).sum(1)
            out.update({"peak_charging": int(conc.max()), "peak_charging_mw": conc.max() * p.charge_kw / 1000,
                        "charge_sessions": int(len(ce)), "queue_min_mean": float(ce.queue_min.mean()),
                        "queue_min_p90": float(ce.queue_min.quantile(0.9)),
                        "peak_queued": int(lw.queued.max()) if len(lw) else 0,
                        "per_site_peak": ce.groupby("site").apply(
                            lambda g: int(((g.t0.to_numpy()[None, :] <= grid[:, None]) &
                                           (g.t1.to_numpy()[None, :] > grid[:, None])).sum(1).max()),
                            include_groups=False).to_dict()})
        self.state_df = log
        return out
