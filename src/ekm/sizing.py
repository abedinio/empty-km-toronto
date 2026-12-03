"""Fleet sizing (Step 8): fleet-size curves and the smallest fleet meeting the
service target (mean wait <= target, served >= target_served), averaged over seeds.

Run as `python -m ekm.sizing [grid|size|charging|induced|sensitivity|all] [date]`.
Every individual run is appended to data/processed/runs.csv.
"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import replace
from multiprocessing import Pool

import numpy as np
import pandas as pd

from . import config, scenario
from .paths import INTERIM, PROCESSED
from .sim.core import SimParams, Simulator

RUNS = PROCESSED / "runs.csv"
WORKERS = max(1, (os.cpu_count() or 2) - 1)


def params(cfg, policy="P1_park", charging="C0_none", **over) -> SimParams:
    s, b = cfg["sim"], cfg["battery"]
    p = SimParams(batch_seconds=s["batch_seconds"], max_wait_min=s["max_wait_min"],
                  max_pickup_min=s["max_pickup_min"], board_min=s["board_min"], dispatch=s["dispatch"],
                  policy=policy, charging=charging, rebalance_every_min=s["rebalance_every_min"],
                  rebalance_horizon_min=s["rebalance_horizon_min"], idle_to_depot_min=s["idle_to_depot_min"],
                  usable_km=b["usable_km"], kwh_per_km=b["kwh_per_km"], charge_kw=b["charge_kw"],
                  soc_min=b["soc_min"], soc_target=b["soc_target"], soc_init=tuple(b["soc_init"]),
                  start_min=s["start_hour"] * 60, report_from_min=s["report_from_hour"] * 60,
                  report_to_min=(24 + s["report_from_hour"]) * 60)
    return replace(p, **{k: v for k, v in over.items() if hasattr(p, k)})


def _trips(date, seed, cfg, placement, scale, esf, trip_cv):
    key = f"{date}_{seed}_{placement}_{scale}_{esf}_{trip_cv}"
    f = INTERIM / "trips" / f"trips_{key}.parquet"
    ctx, od, diag = scenario.build(date, cfg, placement, esf)
    if f.exists():
        return ctx, pd.read_parquet(f)
    f.parent.mkdir(exist_ok=True)
    c2 = dict(cfg, trip_cv=trip_cv)
    _, t, _, _ = scenario.trips_for(date, seed, c2, placement, scale, esf)
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    t.to_parquet(tmp)
    os.replace(tmp, f)
    return ctx, t


def run_one(job: dict) -> dict:
    cfg = config.load()
    if "n_depots" in job:
        cfg["n_depots"] = job["n_depots"]
    date, N, seed = job["date"], job["fleet"], job["seed"]
    placement = job.get("placement", cfg["placement"])
    esf = job.get("esf")
    trip_cv = job.get("trip_cv", cfg["trip_cv"])
    ctx, trips = _trips(date, seed, cfg, placement, job.get("scale", 1.0), esf, trip_cv)
    if "n_depots" in job and job["n_depots"] != config.load()["n_depots"]:
        from .sim.charging import depots
        o = trips[["o_x", "o_y"]].to_numpy()
        ctx.depot_xy, _ = depots(o, job["n_depots"])
    p = params(cfg, job["policy"], job["charging"], **job.get("over", {}))
    t0 = time.time()
    sim = Simulator(ctx, trips, N, p, seed=seed)
    m = sim.run()
    m.pop("per_site_peak", None)
    m.update({"date": date, "seed": seed, "scale": job.get("scale", 1.0), "placement": placement,
              "esf": ctx.tm.empty_speed_factor, "trip_cv": trip_cv, "tag": job.get("tag", ""),
              "over": json.dumps(job.get("over", {})), "n_depots": job.get("n_depots", cfg["n_depots"]),
              "runtime_s": round(time.time() - t0, 1)})
    if job.get("keep_state"):
        sim.state_df.assign(fleet=N, policy=job["policy"], charging_scenario=job["charging"], seed=seed).to_csv(
            PROCESSED / f"state_{date}_{job['policy']}_{job['charging']}_{N}.csv", index=False)
    return m


def run_many(jobs: list[dict]) -> pd.DataFrame:
    if not jobs:
        return pd.DataFrame()
    cfg = config.load()
    seen = set()
    for j in jobs:  # build shared caches sequentially to avoid races between workers
        k = (j["date"], j["seed"], j.get("placement", cfg["placement"]), j.get("scale", 1.0), j.get("esf"),
             j.get("trip_cv", cfg["trip_cv"]))
        if k not in seen:
            seen.add(k)
            _trips(*k[:2], cfg, *k[2:])
    with Pool(min(WORKERS // 2 + 1, len(jobs))) as pool:
        res = pool.map(run_one, jobs, chunksize=1)
    df = pd.DataFrame(res)
    df.to_csv(RUNS, mode="a", header=not RUNS.exists(), index=False)
    return df


def meets(df: pd.DataFrame, target_wait, target_served) -> bool:
    return df.wait_mean.mean() <= target_wait and df.served_share.mean() >= target_served


def size(base: dict, seeds, target_wait, target_served, lo=2000, hi=24000, tol=100) -> tuple[int, pd.DataFrame]:
    """Bisection on fleet size; each probe runs all seeds in parallel."""
    allr = []

    def probe(n):
        r = run_many([dict(base, fleet=int(n), seed=s) for s in seeds])
        allr.append(r)
        return meets(r, target_wait, target_served)

    if not probe(hi):
        return -1, pd.concat(allr)
    while hi - lo > tol:
        mid = int(round((lo + hi) / 2 / 50) * 50)
        if probe(mid):
            hi = mid
        else:
            lo = mid
    return hi, pd.concat(allr)


def grid(cfg, date, policies=None, charging="C0_none", seeds=None):
    seeds = seeds or cfg["seeds"]
    policies = policies or cfg["policies"]
    jobs = [dict(date=date, fleet=n, seed=s, policy=pol, charging=charging, tag="grid")
            for pol in policies for n in cfg["fleet_grid"] for s in seeds]
    df = run_many(jobs)
    df.to_csv(PROCESSED / f"fleet_curves_{date}_{charging}.csv", index=False)
    return df


def size_all(cfg, date, combos, seeds=None, tag="size", **base_extra):
    seeds = seeds or cfg["seeds"]
    tw = target_wait(cfg, date)
    from concurrent.futures import ThreadPoolExecutor

    def one(combo):
        pol, ch = combo
        base = dict(date=date, policy=pol, charging=ch, tag=tag, **base_extra)
        return pol, ch, base, *size(base, seeds, tw, cfg["sim"]["target_served"], lo=3000, hi=16000)

    # warm shared caches once, then size up to two combos at a time
    run_many([dict(date=date, policy=combos[0][0], charging="C0_none", fleet=100, seed=s, tag="warmup",
                   **base_extra) for s in seeds])
    with ThreadPoolExecutor(max_workers=2) as ex:
        results = list(ex.map(one, combos))
    out = []
    for pol, ch, base, n, runs in results:
        at = runs[runs.fleet == n]
        row = {"date": date, "policy": pol, "charging": ch, "fleet_needed": n, "target_wait": tw,
               **{k: base_extra[k] for k in base_extra if k != "over"}, "over": json.dumps(base_extra.get("over", {}))}
        for c in ["served_share", "wait_mean", "wait_p50", "wait_p90", "empty_share", "period1_share",
                  "period2_share", "km_total", "km_ontrip", "km_enroute", "km_rebalancing", "km_to_depot",
                  "km_to_charger", "utilization", "km_per_vehicle", "energy_kwh", "peak_charging",
                  "peak_charging_mw", "queue_min_mean", "peak_queued"]:
            if c in at:
                row[c] = at[c].mean()
                row[c + "_sd"] = at[c].std()
        print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()
                          if not k.endswith("_sd")}), flush=True)
        out.append(row)
    return pd.DataFrame(out)


def target_wait(cfg, date) -> float:
    a = cfg.get("auto", {})
    if date == cfg.get("rep_saturday") and "target_mean_wait_min_saturday" in a:
        return a["target_mean_wait_min_saturday"]
    return cfg["sim"]["target_mean_wait_min"]


def main(argv):
    cfg = config.load()
    what = argv[0] if argv else "all"
    dates = [argv[1]] if len(argv) > 1 else [cfg["rep_weekday"]]
    for date in dates:
        if what in ("grid", "all"):
            grid(cfg, date)
        if what in ("size", "all"):
            combos = [(p, "C0_none") for p in cfg["policies"]] + [(p, "C2_depots") for p in cfg["policies"]]
            df = size_all(cfg, date, combos)
            df.to_csv(PROCESSED / f"sizing_{date}.csv", index=False)
        if what in ("charging", "all"):
            charging_runs(cfg, date)
        if what in ("induced", "all"):
            from concurrent.futures import ThreadPoolExecutor
            sc = cfg["induced_demand"]
            for s in sc:  # warm trip caches sequentially
                run_many([dict(date=date, policy="P1_park", charging="C0_none", fleet=100, seed=x, scale=s,
                               tag="warmup") for x in cfg["seeds"][:3]])
            with ThreadPoolExecutor(max_workers=3) as ex:
                rows = list(ex.map(lambda s: size_all(cfg, date, [("P2_rebalance", "C2_depots")],
                                                      seeds=cfg["seeds"][:3], tag=f"induced{s}", scale=s
                                                      ).assign(scale=s), sc))
            pd.concat(rows).to_csv(PROCESSED / f"induced_{date}.csv", index=False)
        if what in ("sensitivity", "all"):
            sensitivity(cfg, date)


def charging_runs(cfg, date):
    """C1 (City L3 only) at the C2-sized fleet; keep state logs for figures."""
    sz = pd.read_csv(PROCESSED / f"sizing_{date}.csv")
    jobs = []
    for pol in cfg["policies"]:
        n = int(sz[(sz.policy == pol) & (sz.charging == "C2_depots")].fleet_needed.iloc[0])
        for ch in ["C1_city_public", "C2_depots"]:
            for s in cfg["seeds"]:
                jobs.append(dict(date=date, fleet=n, seed=s, policy=pol, charging=ch, tag="charging",
                                 keep_state=(s == cfg["seeds"][0])))
        n0 = int(sz[(sz.policy == pol) & (sz.charging == "C0_none")].fleet_needed.iloc[0])
        jobs.append(dict(date=date, fleet=n0, seed=cfg["seeds"][0], policy=pol, charging="C0_none",
                         tag="state", keep_state=True))
    df = run_many(jobs)
    df.to_csv(PROCESSED / f"charging_{date}.csv", index=False)


SENS = [  # (label, low, high) one-at-a-time around P2_rebalance + C2_depots
    ("trip_cv", dict(trip_cv=0.2), dict(trip_cv=0.6)),
    ("empty_speed_factor", dict(esf=0.5), dict(esf=1.0)),
    ("placement", dict(placement="uniform_polygon"), None),
    ("batch_seconds", dict(over={"batch_seconds": 15}), dict(over={"batch_seconds": 60})),
    ("max_pickup_min", dict(over={"max_pickup_min": 10}), dict(over={"max_pickup_min": 20})),
    ("dispatch", dict(over={"dispatch": "hungarian"}), None),
    ("usable_km", dict(over={"usable_km": 250}), dict(over={"usable_km": 450})),
    ("charge_kw", dict(over={"charge_kw": 50}), dict(over={"charge_kw": 150})),
    ("n_depots", dict(n_depots=5), dict(n_depots=25)),
    ("rebalance_every_min", dict(over={"rebalance_every_min": 2}), dict(over={"rebalance_every_min": 10})),
]


def sensitivity(cfg, date, seeds=None):
    from concurrent.futures import ThreadPoolExecutor
    seeds = seeds or cfg["seeds"][:3]
    variants = [(label, which, extra) for label, lo, hi in SENS for which, extra in (("low", lo), ("high", hi))
                if extra is not None]
    for label, which, extra in variants:  # warm caches sequentially
        e = {k: v for k, v in extra.items() if k in ("placement", "esf", "trip_cv")}
        run_many([dict(date=date, policy="P1_park", charging="C0_none", fleet=100, seed=x, tag="warmup", **e)
                  for x in seeds])

    def one(v):
        label, which, extra = v
        df = size_all(cfg, date, [("P2_rebalance", "C2_depots")], seeds=seeds, tag=f"sens_{label}", **extra)
        return df.assign(param=label, which=which, setting=json.dumps(extra))

    with ThreadPoolExecutor(max_workers=3) as ex:
        rows = list(ex.map(one, variants))
    out = pd.concat(rows)
    out.to_csv(PROCESSED / f"sensitivity_{date}.csv", index=False)


if __name__ == "__main__":
    main(sys.argv[1:])
