"""Download raw inputs (City of Toronto open data, OGL-Toronto) into data/raw.

Resource URLs are resolved through CKAN package_show where possible so a
moved file does not break the pipeline.
"""
from __future__ import annotations

import sys
import zipfile

import requests

from .paths import RAW

CKAN = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/"
PTC = "https://opendata.toronto.ca/transportation.services/private-transportation-company-dev"

# (local name, package slug, resource name) -- resolved via package_show
CKAN_FILES = [
    ("summary_stats.csv", "private-transportation-companies-summary-and-trip-data", "summary_stats.csv"),
    ("trips_and_summary_readme.pdf", "private-transportation-companies-summary-and-trip-data", "trips_and_summary_readme"),
    ("operating_hours_readme.pdf", "private-transportation-companies-vehicle-operating-data", "operating_hours_readme"),
    ("city-wards-2952.geojson", "city-wards", "City Wards Data - 2952.geojson"),
    ("ev-chargers-2952.csv", "city-operated-electric-vehicle-charging-station-map",
     "City Operated Electric Vehicle Charging Station Map - 2952.csv"),
    ("address-points-2952.csv", "address-points-municipal-toronto-one-address-repository", "Address Points - 2952.csv"),
    ("centreline-2952.gpkg", "toronto-centreline-tcl", "Centreline - Version 2 - 2952.gpkg"),
    ("svc_most_recent_summary_data.csv", None,
     "https://ckan0.cf.opendata.inter.prod-toronto.ca/dataset/7a0ac637-43da-4e42-a79c-6d8279e21d85/resource/"
     "68c727f5-fd14-46e1-9023-1cd002ab7294/download/svc_most_recent_summary_data.csv"),
]


def resource_url(slug: str, name: str) -> str:
    r = requests.get(CKAN + "package_show", params={"id": slug}, timeout=60)
    r.raise_for_status()
    res = r.json()["result"]["resources"]
    for x in res:
        if x["name"] == name:
            return x["url"]
    for x in res:  # fallback: prefix / substring match
        if name.lower() in x["name"].lower() or name.lower() in x["url"].lower():
            return x["url"]
    raise KeyError(f"{name} not in {slug}: {[x['name'] for x in res]}")


def fetch(url: str, dest, force: bool = False) -> None:
    if dest.exists() and dest.stat().st_size > 0 and not force:
        print(f"have {dest.name}")
        return
    print(f"get  {url} -> {dest.name}", flush=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 22):
                f.write(chunk)
    tmp.rename(dest)


def ptc_zip(kind: str, year: int) -> None:
    """kind: 'trips' or 'operating_hours'."""
    dest = RAW / f"{kind}_{year}.zip"
    fetch(f"{PTC}/{kind}/{kind}_{year}.zip", dest)
    out = RAW / f"{kind}_{year}"
    if not out.exists():
        out.mkdir()
        with zipfile.ZipFile(dest) as z:
            for m in z.infolist():  # guard against path traversal
                if m.filename.startswith("/") or ".." in m.filename:
                    raise ValueError(f"unsafe member {m.filename}")
            z.extractall(out)


def main(argv=None) -> None:
    argv = argv or sys.argv[1:]
    for local, slug, name in CKAN_FILES:
        try:
            fetch(name if slug is None else resource_url(slug, name), RAW / local)
        except Exception as e:  # keep going; report what failed
            print(f"FAILED {local}: {e}")
    years = [int(a) for a in argv] or [2026]
    for y in years:
        ptc_zip("trips", y)
    for y in years:
        ptc_zip("operating_hours", y)


if __name__ == "__main__":
    main()
