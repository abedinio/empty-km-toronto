# Reproduce everything. Runtimes on a 10-core laptop in brackets.
PY ?= .venv/bin/python
RUN = cd src && ../$(PY) -m

.PHONY: all setup data descriptive demand sim sim-saturday extras validate report test clean
all: data descriptive demand sim extras validate report

setup:                ## create the virtual environment (uv or pip)
	uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -e ".[dev]"

data:                 ## download City data (~1.3 GB, ~10 min) [+ Chicago day, slow API]
	$(RUN) ekm.download 2026

descriptive:          ## Part A: D1 measures, D2 unit check, supply [~1 min]
	$(RUN) ekm.ptc_summary
	$(RUN) ekm.ptc_operating

demand:               ## Part B: travel model + synthetic trips for the representative weekday [~30 s]
	$(RUN) ekm.scenario

sim:                  ## Part C: fleet curves + sizing + charging, weekday [~20 min]
	$(RUN) ekm.sizing grid
	$(RUN) ekm.sizing size
	$(RUN) ekm.sizing charging
	$(RUN) ekm.compare
	$(RUN) ekm.wardmap
	$(RUN) ekm.context

sim-saturday:         ## same for the representative Saturday [~15 min]
	$(RUN) ekm.sizing grid 2026-09-12
	$(RUN) ekm.sizing size 2026-09-12
	$(RUN) ekm.compare 2026-09-12

extras: sim-saturday  ## induced demand, sensitivity, min-fleet bound [~90 min]
	$(RUN) ekm.sizing induced
	$(RUN) ekm.sizing sensitivity
	$(RUN) ekm.minfleet_run

validate:             ## Chicago aggregation-bias test [~20 min + download]
	$(RUN) ekm.chicago

report:               ## figures + docs/index.html
	$(RUN) ekm.figures
	$(RUN) ekm.report

test:
	cd src && ../$(PY) -m pytest -q ../tests

clean:
	rm -rf data/interim/* data/processed/runs.csv
