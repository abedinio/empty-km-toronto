# Empty Kilometres: sizing a robotaxi fleet for Toronto

How much of Toronto's ride-hail driving carries no passenger? How many centrally
dispatched robotaxis would serve the same trips at today's service level? Would
empty driving go down or up, and where would the fleet charge?

Built entirely on City of Toronto open data for the
[Toronto Open Data Awards 2026](https://open.toronto.ca/toronto-open-data-awards-2026-call-for-submissions/)
(category: Open Data Analysis).

**Report:** https://abedinio.github.io/empty-km-toronto/ · **Data notes:** [docs/data_notes.md](docs/data_notes.md)

## Findings (representative weekday, 3 Sept 2026; Saturday in the report)

* **Empty share of ride-hail km:** 34.6% of City-routed km in 2025 (1.08 M km/day), which reproduces
  Young, Allen & Wang (2026) exactly. It fell to 25.5% in Jan–Sept 2026 and 23% in September 2026,
  as trips rose 13% and active vehicles fell 7%. The gap is a change over time, not routed vs reported km.
* **Today's supply:** ~34,000 vehicles active per day; median peak of ~10,300 logged in at once.
* **Robotaxi fleet at today's mean wait (6.55 min, ≥ 98% served):** 6,500–9,800 vehicles depending on idle and
  charging policy. That is about today's peak supply scaled to the same Toronto-internal trips (~6,900), and a
  fraction of the ~23,000 human-driven vehicles that serve those trips over a day.
* **Weekday empty km go down in every modelled scenario, by 9–35%** (total VKT −3% to −7%). On a Saturday,
  depot return with depot charging pushes them 2% *above* today's. They would roughly triple if the fleet ran at
  Waymo California's 43–45% empty share. With just 10% induced demand, total VKT exceeds today's.
* **Theoretical floor:** with perfect foresight and waits of up to 6.55 min, 5,341 vehicles could serve the weekday
  (Vazifeh-style minimum fleet). Real-time rebalancing needs 22% more.
* **Validation (Chicago):** coarse ward × hour aggregation makes the fleet look 8% smaller than trip-level data,
  with the empty share almost unchanged. This is reported as an uncertainty band.
* **Traffic context (rough):** ride-hail is ~7% of estimated weekday vehicle-km citywide (midblock counts ×
  Centreline road km), and far more downtown. A robotaxi fleet for the Toronto-internal trips would be ~4.6%.
* **Charging:** ~350 MWh/day and ~270 fast-charging ports (~27 MW) for the weekday fleet. The City's
  23 Level 3 ports cannot sustain it: queues build to thousands of vehicles.

Full numbers, figures, limitations and policy recommendations are in the report.

## Reproduce

Requires Python 3.11+, ~6 GB of free disk, and 16 GB of RAM recommended.

```sh
make setup        # virtualenv + dependencies (uses uv; or: pip install -e ".[dev]")
make data         # downloads City data (~1.3 GB; slow mirror ~10 min)
make all          # every step below
make test         # unit + data tests
```

| Target | What it does | Runtime (10-core laptop) |
|---|---|---|
| `descriptive` | D1 measures M1/M2/M3, D2 unit check, supply, per-vehicle deciles | ~1 min |
| `demand` | travel model + synthetic trips for the representative weekday | ~30 s |
| `sim` | fleet curves, sizing (bisection, 5 seeds), charging, today-vs-robotaxi comparison, ward map | ~20 min |
| `extras` | Saturday, induced demand, sensitivity tornado, minimum-fleet bound | ~2 h |
| `validate` | Chicago aggregation-bias test (Socrata API download can be slow) | ~30 min |
| `report` | figures (PNG + CSV table each) and `docs/index.html` | ~20 s |

Every assumption is in [config.yaml](config.yaml). Every simulation run is appended to `data/processed/runs.csv`.

## The simulator (reusable)

`src/ekm/sim/` is a batch-synchronous fleet simulator: 30-second dispatch batches, greedy or Hungarian
matching, three idle policies (park, rebalance, depot), and three charging regimes (none, finite public
ports with FIFO queues, depots with unlimited ports). It takes a table of requests (`t_request`, `o_x`,
`o_y`, `d_x`, `d_y`, `ontrip_min`, `ontrip_km`) in any projected CRS, plus a `TravelModel`:

```python
import numpy as np
from ekm.sim.core import Simulator, SimParams, Context
from ekm.travel import TravelModel

tm = TravelModel(c_within=1.38, c_between=1.29, speed_kmh=[30.0] * 24, empty_speed_factor=0.63)
ctx = Context(tm=tm, ward_codes=[], ward_grid=(0, 0, 1, np.zeros((1, 1), int)),
              ward_xy=np.zeros((0, 2)), expected_by_hour=np.zeros((24, 0)))
metrics = Simulator(ctx, trips, n_vehicles=7000, p=SimParams(policy="P1_park"), seed=1).run()
```

It returns served share, wait mean/P50/P90, vehicle-km by activity (CPUC periods), utilisation, energy and
charging peaks. `ekm.sim.minfleet` computes the Vazifeh et al. minimum-fleet bound for the same trips.
`ekm.chicago` shows how to drive it with another city's data.

## Layout

```
src/ekm/        download, ptc_summary (D1), ptc_operating (D2), ptc_trips (D3), geo, travel, demand,
                scenario, sizing, compare, wardmap, context (D7), chicago, minfleet_run, figures, report
src/ekm/sim/    core (simulator), dispatch, rebalance, charging, minfleet
data/processed/ small outputs (committed); data/raw and data/interim are git-ignored
docs/           index.html (report), figures/ (PNG + CSV), data_notes.md
tests/          toy cases (hand-computed waits and km, min-fleet), invariants, data checks
```

## Limitations

The demand is synthetic below the ward × hour level, and the travel model is calibrated straight-line, not
routed. Robotaxi battery and depot parameters are assumptions. Today's multi-app drivers are compared as a
*system*, not as a prediction of any operator. See section 10 of the report.

## Data and licences

Code: MIT ([LICENSE](LICENSE)). Data: City of Toronto, under the
[Open Government Licence – Toronto](https://open.toronto.ca/open-data-license/):
[PTC Summary and Trip Data](https://open.toronto.ca/dataset/private-transportation-companies-summary-and-trip-data/),
[PTC Vehicle Operating Data](https://open.toronto.ca/dataset/private-transportation-companies-vehicle-operating-data/),
[City Wards](https://open.toronto.ca/dataset/city-wards/),
[Address Points](https://open.toronto.ca/dataset/address-points-municipal-toronto-one-address-repository/),
[City-operated EV charging stations](https://open.toronto.ca/dataset/city-operated-electric-vehicle-charging-station-map/).
Validation data: [City of Chicago TNP trips](https://data.cityofchicago.org/d/6dvr-xwnh) (City of Chicago terms of use).

Prior work: Young, Allen & Wang (2026), *How Much Ridehail Travel Is Deadheading?*, Transport Findings;
Abdelhalim (2026), *Millions of Trips, 'Waymo' Empty Miles*, Transport Findings; Vazifeh et al. (2018), *Nature* 557.
