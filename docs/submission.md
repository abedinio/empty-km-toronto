# Toronto Open Data Awards 2026: submission draft

Paste-ready text for the form. Check the closing time on the form; applications close **Friday, 4 December 2026**.
Links assume the repository is published as abedinio/empty-km-toronto with Pages from /docs.

**Project name:** Empty Kilometres: sizing a robotaxi fleet for Toronto

**Category:** Open Data Analysis

**Links:** report https://abedinio.github.io/empty-km-toronto/ · code https://github.com/abedinio/empty-km-toronto (MIT)

## Short description (≈50 words)

How much ride-hail driving in Toronto carries no passenger, and would robotaxis make it better or worse? Using the
City's ride-hail data, we measure today's empty kilometres. We then simulate a centrally dispatched robotaxi fleet
serving the same trips, to size the fleet, its empty driving and the charging it would need.

## The questions

1. How much of Toronto's ride-hail driving carries no passenger, and when?
2. How many centrally dispatched robotaxis would serve the same trips at today's service level?
3. Would empty driving go down or up, and where would the fleet charge?

Waymo plans to carry riders in Toronto from 2028. The City needs this evidence before it sets the rules.

## Datasets used

* Private Transportation Companies – Summary and Trip Data: https://open.toronto.ca/dataset/private-transportation-companies-summary-and-trip-data/
* Private Transportation Companies – Vehicle Operating Data: https://open.toronto.ca/dataset/private-transportation-companies-vehicle-operating-data/
* City Wards: https://open.toronto.ca/dataset/city-wards/
* Address Points (Municipal) – Toronto One Address Repository: https://open.toronto.ca/dataset/address-points-municipal-toronto-one-address-repository/
* City-operated Electric Vehicle Charging Station Map: https://open.toronto.ca/dataset/city-operated-electric-vehicle-charging-station-map/
* External validation: City of Chicago Transportation Network Providers – Trips

## Key findings

* In 2025, 34.6% of City-routed ride-hail km were empty (1.08 million km/day). That reproduces the published
  figure exactly. By September 2026 it had fallen to 23%, as trips rose 13% and active vehicles fell 7%.
* About 6,500–9,800 robotaxis would serve one weekday's Toronto-internal trips at today's 6.55-minute mean wait.
  That is roughly today's peak number of drivers logged in for those trips, but a fraction of the ~23,000
  human-driven vehicles that serve them over a day.
* Under efficient central dispatch, empty km fall by 9–35% on a weekday. They rise when idle cars drive back to
  depots and chargers (+2% on a Saturday), when cheaper rides draw 10% more trips (total driving then exceeds
  today's), or if the fleet ran like Waymo does in California (43–45% empty, about 3× today's empty km).
* Charging is the binding constraint: ~350 MWh/day and ~270 fast-charging ports (~27 MW) at peak. The City's 23
  public Level 3 ports cannot sustain a fleet; queues grow to thousands of vehicles.

## What is new

The work builds on Young, Allen & Wang (2026), who measured deadheading with the same data. New here:
robotaxi fleet sizing for Toronto, idle-policy and charging scenarios, a charging-infrastructure estimate, the
reconciliation of the routed vs reported empty-km measures (and of the 2025 vs 2026 figures), and a reusable,
tested open-source fleet simulator validated against Chicago trip-level data.

## Impact

* **Transportation Services** and **Municipal Licensing & Standards (vehicle-for-hire)**: an evidence base for
  automated-vehicle licensing. The report recommends that operators report empty km by CPUC-style period, ward and
  hour, using the same format as today's PTC vehicle operating data. It also recommends reporting idle locations,
  charging sites and energy, and the full wait-time distribution.
* **Environment, Climate & Forestry**: the charging and grid demand of a robotaxi fleet, compared with the City's
  public charging network.
* **Researchers**: the authors of the 2026 deadheading paper, for comparing measures; the simulator is reusable
  for other cities (`pip install` from the repository).

## Checklist before submitting

- [ ] Make the GitHub repository public; enable Pages from `/docs`.
- [ ] Check both links above open.
- [ ] "Submit a project" on each dataset page listed above.
- [ ] Send the report to Transportation Services, MLS and the paper's authors.
