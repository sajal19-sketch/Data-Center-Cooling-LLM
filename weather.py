#!/usr/bin/env python3
"""
Download a full year of REAL hourly weather for every lab site, so the
simulator stops using made-up weather.

Source: Open-Meteo historical archive (free, no account).
    python3 weather.py              # downloads 2025 for all 8 sites
    python3 weather.py --year 2024
    python3 weather.py --remove     # go back to synthetic weather

Saved to weather/<site>.json. inventor.py, workshop.py and the lab tests
use these files automatically when they exist.
"""

import argparse
import json
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "weather"
COORDS = {
    "phoenix": (33.45, -112.07), "dallas": (32.78, -96.80), "ashburn": (39.04, -77.49),
    "queretaro": (20.59, -100.39), "santiago": (-33.45, -70.67), "singapore": (1.35, 103.82),
    "dublin": (53.35, -6.26), "hamina": (60.57, 27.20),
}
VARS = "temperature_2m,relative_humidity_2m,cloud_cover,is_day"


def fetch(lat, lon, year):
    url = (f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}"
           f"&start_date={year}-01-01&end_date={year}-12-31&hourly={VARS}&timezone=auto")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.loads(r.read())
        except (urllib.error.URLError, ssl.SSLError) as e:
            if attempt == 2:
                raise
            time.sleep(3)


def main():
    p = argparse.ArgumentParser(description="Download real hourly weather for the lab sites")
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--remove", action="store_true", help="delete downloaded weather (use synthetic again)")
    args = p.parse_args()

    if args.remove:
        for f in OUT.glob("*.json"):
            f.unlink()
        print("Removed downloaded weather. The simulator will use synthetic weather.")
        return

    OUT.mkdir(exist_ok=True)
    ok = 0
    for sid, (lat, lon) in COORDS.items():
        print(f"  {sid:<10} ", end="", flush=True)
        try:
            data = fetch(lat, lon, args.year)
        except Exception as e:
            print(f"failed ({e}). Check your internet connection.")
            continue
        h = data.get("hourly", {})
        t = h.get("temperature_2m") or []
        if len(t) < 8000:
            print(f"incomplete ({len(t)} hours), skipped")
            continue
        out = {k: h.get(k) for k in VARS.split(",")}
        out.update({"year": args.year, "lat": lat, "lon": lon, "timezone": data.get("timezone"),
                    "source": "Open-Meteo historical weather archive"})
        (OUT / f"{sid}.json").write_text(json.dumps(out))
        vals = [x for x in t if x is not None]
        print(f"{len(t)} hours  min {min(vals):.1f}C  max {max(vals):.1f}C")
        ok += 1
        time.sleep(1)                     # be polite to the free service
    print(f"\nDownloaded {ok}/{len(COORDS)} sites to {OUT.relative_to(HERE)}/.")
    if ok:
        print("inventor.py and workshop.py will now use real weather automatically.")
    if ok < len(COORDS):
        sys.exit(1)


if __name__ == "__main__":
    main()
