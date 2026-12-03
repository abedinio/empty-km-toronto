#!/bin/sh
# long simulation batch (weekday extras + Saturday); see Makefile for the full pipeline
set -e
cd "$(dirname "$0")/src"
PY=../.venv/bin/python
$PY -m ekm.sizing charging
$PY -m ekm.sizing grid 2026-09-12
$PY -m ekm.sizing size 2026-09-12
$PY -m ekm.sizing induced
$PY -m ekm.sizing sensitivity
echo BATCH_DONE
