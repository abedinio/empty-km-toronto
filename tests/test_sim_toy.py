"""Hand-computable simulator and min-fleet cases (no data download needed)."""
import numpy as np
import pandas as pd
import pytest

from ekm.sim.core import BUSY, Context, SimParams, Simulator
from ekm.sim.dispatch import greedy, hungarian
from ekm.sim.minfleet import min_fleet, toy_check
from ekm.travel import TravelModel

TM = TravelModel(1.0, 1.0, [60.0] * 24, 1.0, 0.0)  # 1 km per minute, circuity 1


def ctx():
    return Context(tm=TM, ward_codes=[], ward_grid=(0.0, 0.0, 1.0, np.zeros((1, 1), int)),
                   ward_xy=np.zeros((0, 2)), expected_by_hour=np.zeros((24, 0)))


def line_trips():
    # 3 trips on the x-axis, requests at 05:00 (300 min) and later
    return pd.DataFrame({
        "t_request": [300.0, 300.0, 330.0],
        "o_x": [1000.0, 9000.0, 0.0], "o_y": [0.0, 0.0, 0.0],
        "d_x": [5000.0, 9000.0, 3000.0], "d_y": [0.0, 0.0, 0.0],
        "ontrip_min": [4.0, 4.0, 3.0], "ontrip_km": [4.0, 0.0, 3.0],
    })


def run_two_vehicles():
    p = SimParams(batch_seconds=30, board_min=1.0, start_min=300, report_from_min=240, report_to_min=500,
                  max_wait_min=15, max_pickup_min=15)
    s = Simulator(ctx(), line_trips(), 2, p, seed=0)
    s.x[:] = [0.0, 10000.0]
    s.y[:] = 0.0
    return s, s.run()


def test_two_vehicles_three_trips_hand_computed():
    s, m = run_two_vehicles()
    # request 0 at x=1km: vehicle A at 0 -> 1 km -> 1 min wait; request 1 at 9 km: vehicle B at 10 -> 1 min
    # request 2 at t=330 at x=0: A is at 5 km (free at 306), B at 9 km -> A, 5 km -> 5 min
    assert m["served"] == 3
    np.testing.assert_allclose(sorted(s.wait), [1.0, 1.0, 5.0])
    assert m["km_enroute"] == pytest.approx(1 + 1 + 5)
    assert m["km_ontrip"] == pytest.approx(7)
    assert m["empty_share"] == pytest.approx(7 / 14)


def test_invariants():
    s, m = run_two_vehicles()
    served = ~np.isnan(s.wait)
    assert (s.wait[served] >= 0).all()           # pickup never before request
    assert np.isin(s.state, range(7)).all()      # exactly one state per vehicle (enum array)
    parts = sum(m[f"km_{k}"] for k in ["ontrip", "enroute", "rebalancing", "to_depot", "to_charger"])
    assert parts == pytest.approx(m["km_total"])


def test_battery_never_negative_with_charging():
    rng = np.random.default_rng(1)
    n = 400
    t = pd.DataFrame({"t_request": np.sort(rng.uniform(240, 1600, n)),
                      "o_x": rng.uniform(0, 20000, n), "o_y": rng.uniform(0, 20000, n),
                      "d_x": rng.uniform(0, 20000, n), "d_y": rng.uniform(0, 20000, n),
                      "ontrip_min": rng.uniform(5, 30, n)})
    t["ontrip_km"] = t.ontrip_min * 0.5
    c = ctx()
    c.depot_xy = np.array([[10000.0, 10000.0]])
    p = SimParams(charging="C2_depots", usable_km=100, soc_init=(0.1, 0.25), start_min=240)
    s = Simulator(c, t, 6, p, seed=0)
    m = s.run()
    assert m["charge_sessions"] > 0
    assert (s.soc_km >= -1e-9).all()


def test_dispatch_greedy_and_hungarian():
    req = np.array([[0.0, 0.0], [1000.0, 0.0]])
    veh = np.array([[900.0, 0.0], [2000.0, 0.0]])
    f = lambda d: np.asarray(d) * 1.0
    g = greedy(req, veh, f, 15)
    h = hungarian(req, veh, f, 15)
    # greedy (FCFS) gives request 0 the nearest vehicle (0.9 km), request 1 gets 1.0 km -> total 1.9
    assert sorted((r, v) for r, v, _ in g) == [(0, 0), (1, 1)]
    # hungarian minimises total: same here (0.9 + 1.0 < 2.0 + 0.1)
    assert sum(c for *_, c in h) == pytest.approx(1.9)


def test_minfleet_toy():
    assert toy_check()["min_fleet"] == 2


def test_minfleet_chain():
    # four back-to-back trips at the same spot -> one vehicle
    t = pd.DataFrame({"t_request": [0.0, 10.0, 20.0, 30.0], "ontrip_min": [5.0] * 4,
                      "o_x": [0.0] * 4, "o_y": [0.0] * 4, "d_x": [0.0] * 4, "d_y": [0.0] * 4})
    assert min_fleet(t, TM)["min_fleet"] == 1


def test_sizing_monotone_in_demand():
    """More requests at the same fleet -> wait does not fall."""
    rng = np.random.default_rng(3)

    def trips(n):
        return pd.DataFrame({"t_request": np.sort(rng.uniform(300, 400, n)),
                             "o_x": rng.uniform(0, 8000, n), "o_y": rng.uniform(0, 8000, n),
                             "d_x": rng.uniform(0, 8000, n), "d_y": rng.uniform(0, 8000, n),
                             "ontrip_min": np.full(n, 10.0), "ontrip_km": np.full(n, 5.0)})
    p = SimParams(start_min=240, report_from_min=240, report_to_min=500)
    w = [Simulator(ctx(), trips(n), 20, p, seed=0).run()["wait_mean"] for n in (50, 150, 300)]
    assert w[0] <= w[1] <= w[2]
