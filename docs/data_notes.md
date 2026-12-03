# Data notes

Checked on 2026-12-02/03 against the City of Toronto open data portal (CKAN) and the
two PTC readme PDFs (v1.2, 2026-07-23). Numbers below are reproduced by
`make descriptive`; the CSVs live in `data/processed/`.

## 1. Readme findings (the spec's VERIFY items)

| Item | Finding |
|---|---|
| `time_*` units | **Minutes** (readme: "Minutes the vehicle spent …"). Per vehicle-hour they sum to ≤ 60. |
| `dist_*` units | **Kilometres**. `*_routed` = City-routed shortest-travel-time path **inside Toronto only**; `dist_ontrip_reported` = PTC-reported, may include travel outside Toronto. |
| Wait time | `waittime_*_avg` (D1) and `waittime_avg` (D3) = request → driver arrival, minutes. Same definition as the simulator's wait. |
| D3 suppression | OD-hour cells with < 10 trips are rolled up to **community council**; ward fields then read `Not included elsewhere`. Missing OD cells mean zero completed trips in an un-suppressed cell. |
| De-duplication | Overlapping multi-app records are de-duplicated per VIN, priority on-trip > waiting > en route > available. |
| Known gaps | 2025-05-26 to 2025-05-28 missing in trip and operating data; cancellation counts drop from Jan 2026 (method change under investigation), so we do not use cancellations. |
| Routing caveat | The City notes routed *available* distances "may understate actual distances travelled", since cruising drivers do not follow shortest paths. |
| `hr` | Text with UTC offset (`2026-09-01 19:00:00-04`). The first 19 characters are local wall-clock time; we use them directly. |

## 2. Unit check (Step 1)

D2 (per vehicle per hour), summed by local date, against D1 for every day of
September 2026: the ratios for active vehicles, all four `time_*`, all four `dist_*`
and trips started are between **0.9999 and 1.0000**
(`unitcheck_d2_over_d1_2026-09.csv`). So D1 is the exact daily roll-up of D2,
and the units above are confirmed.

## 3. Routed vs reported, and reconciling with Young, Allen & Wang (2026)

Three measures (Step 2):

* **M1 routed** = (available + en route routed km) / all routed km (the City's definition)
* **M2 mixed** = empty routed km / (empty routed + on-trip *reported* km)
* **M3 time** = (available + en route minutes) / all logged-in minutes (waiting counts as trip time)

| Year | M1 | M2 | M3 | Empty routed km/day | All routed km/day | Reported ÷ routed on-trip km |
|---|---|---|---|---|---|---|
| 2020 | 40.7% | 37.3% | 52.1% | 481k | 1.18M | 1.15 |
| 2021 | 33.1% | 30.0% | 44.6% | 356k | 1.08M | 1.15 |
| 2022 | 26.7% | 23.8% | 36.3% | 408k | 1.53M | 1.17 |
| 2023 | 30.2% | 26.8% | 41.0% | 663k | 2.20M | 1.18 |
| 2024 | 34.7% | 31.0% | 46.4% | 952k | 2.74M | 1.18 |
| **2025** | **34.6%** | 30.9% | 47.6% | **1.077M** | **3.11M** | 1.19 |
| 2026 (Jan–Sep) | 25.5% | 22.2% | 39.6% | 786k | 3.08M | 1.20 |

**Reconciliation.** For calendar 2025, M1 = 34.6% and 1.077 million empty routed
km per day out of 3.11 million: these match the paper's "about one-third" and
"~1.08 million km/day", and its "over 3 million km". **The paper's figure is
the routed (M1) measure; there is no definitional gap.**

The lower figure in the spec (2026-09-30: 14.61% + 9.96% = 24.6%) is a **2026**
number. The drop is real in the data and gradual, not a step:

* Jan–Nov 2025 M1 = 35.1%; Dec 2025 = 30.1%; Sept 2026 = 23.1%.
* Routed *available* km fell from ~960k/day (Sept 2025) to ~400k/day (Sept 2026),
  while *en route* km rose from ~186k to ~331k/day.
* Trips per day rose ~13% (240k → 272k) while active vehicles fell ~7% (36.6k → 34.1k):
  a tighter market, with fewer idle drivers cruising and more driving to pickups.
* Available km per available hour also fell (14.4 → 12.0 km/h), so idle drivers
  are parking more and cruising less.

We cannot rule out a processing change contributing (the readme flags a January
2026 method change for cancellations), but nothing in the readme says routing
changed, and the decline is smooth across months. We would welcome comparing
notes with the authors.

**Routed vs reported.** Reported on-trip km are 15–20% higher than routed
on-trip km in every year. Two documented reasons: reported km include driving
outside Toronto (routed km stop at the boundary), and routed km follow the
shortest-time path. M2 puts empty routed km over reported on-trip km, so it is
3–4 points lower than M1. We use M2 when comparing with the simulation,
because synthetic on-trip km follow D3's (reported) trip distances.

## 4. Supply (Step 3), September 2026

* Daily active vehicles: median 34,112 (range 28,108–37,165). 70,057 distinct vehicles in the month.
* Peak concurrent supply (vehicle-hours online in the busiest clock hour = average
  vehicles logged in): median **10,348**, usually at 17:00–18:00.
* On 2026-09-03 (representative weekday): 33,869 active, peak 10,016 online at
  17:00, 8,312 of them engaged (en route, waiting or on trip).
* Half the vehicles drive under 7.6 h/week. The top decile (40+ h/week) supplies
  36% of all hours. Empty time share is ~30–34% from the 3rd decile up. The very
  lightest users (< 0.7 h/week) are emptier, but part-time drivers in general are not.

## 5. Representative days (Step 4)

Median-demand Tuesday–Thursday and Saturday of September 2026, excluding Labour Day:
**2026-09-03** (Thu) and **2026-09-12** (Sat). Target mean wait = that day's
`waittime_nonwav_avg`: 6.55 min (weekday), 6.70 min (Saturday).

## 6. Scope of simulated demand (Step 6)

September 2026 trip shares by scope: Toronto→Toronto with both wards known 68.1%,
Toronto→Toronto with a ward suppressed 10.7%, Pearson Airport 4.2%, other
municipalities 17.0%. We simulate the **78.8% Toronto-internal** trips. Suppressed
rows are reallocated to wards inside their stated community council, in
proportion to the month's un-suppressed volumes for the same OD and hour
(largest-remainder rounding). Trip totals are conserved exactly (tested).

On the representative weekday, Toronto-internal trips are 78.3% of trips but
**68.5% of on-trip vehicle time** (airport and suburban trips are long). Today's
fleet figures are scaled by 68.5% when compared with the simulated fleet.

## 7. Travel model calibration (Step 5)

* Circuity (trip-weighted, reported km ÷ mean straight-line distance between
  random address points of the ward pair): within-ward **1.38**, between-ward **1.29**.
* Speed by hour (weekday): 19.6 km/h (17:00) to 42.1 km/h (04:00).
* **Empty-leg speed factor 0.63**: on the representative day, today's en-route
  routed km/h is 63% of on-trip routed km/h (pickup legs are short, local and
  slow). Applied to all empty legs; sensitivity 0.5 and 1.0.

## 8. Other layers

* City wards: 25 polygons; labels built as `AREA_SHORT_CODE - AREA_NAME` match D3 exactly (tested).
* Address points: 524,926 in the 25 wards, used to place pickups and drop-offs.
* City-operated EV chargers: **82 sites, 382 Level 2 ports, 23 Level 3 ports at 10 sites**;
  30 sites are Green P (depot proxies). City-operated public charging only, not all chargers in Toronto.

## 9. Privacy

Only aggregated, de-identified open data is used. Hashed `vehid`s are used for
per-vehicle statistics within one month and never linked to anything else.
