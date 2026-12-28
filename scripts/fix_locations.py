#!/usr/bin/env python3
"""Correct restaurants that NYC Tourism pinned in the wrong place.

Each street address is looked up in NYC Planning's public GeoSearch. A pin more
than 0.3 miles from its own address is moved, and the change is recorded on the
restaurant as `locationCorrected`. Uncertain lookups are left alone.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

API = "https://geosearch.planninglabs.nyc/v2/search?"
LIMIT_MILES = 0.3


def miles(a: dict, b: dict) -> float:
    lat = math.radians((a["lat"] + b["lat"]) / 2)
    return math.hypot((a["lat"] - b["lat"]) * 69.0, (a["lon"] - b["lon"]) * 69.17 * math.cos(lat))


def pick(features: list[dict], address: str) -> dict | None:
    """The first exact house-number match in the address's ZIP code."""
    number = re.match(r"\s*([\d-]+)", address)
    zip_code = re.search(r"\b1\d{4}\b", address)
    for feature in features:
        found = feature["properties"]
        if (
            number
            and zip_code
            and str(found.get("housenumber", "")).replace("-", "") == number[1].replace("-", "")
            and found.get("postalcode") == zip_code[0]
        ):
            lon, lat = feature["geometry"]["coordinates"]
            return {"lat": lat, "lon": lon, "borough": found.get("borough"), "neighborhood": found.get("neighbourhood")}
    return None


def look_up(restaurant: dict) -> dict | None:
    address = (restaurant.get("address") or {}).get("raw") or ""
    if not address:
        return None
    text = re.sub(r",\s*[^,]*\bfl\.?(?=,)", "", address)
    try:
        with urlopen(API + urlencode({"text": text.replace(",", ", "), "size": 5}), timeout=15) as response:
            return pick(json.load(response)["features"], text)
    except (OSError, ValueError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("public/data/restaurants.json"))
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    dataset = json.loads(args.data.read_text("utf-8"))
    restaurants = dataset["restaurants"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        places = list(pool.map(look_up, restaurants))
    for restaurant, place in zip(restaurants, places):
        if not place:
            continue
        now = restaurant.get("coordinates") or {}
        lon = now.get("lon", now.get("lng"))
        off = miles({"lat": now["lat"], "lon": lon}, place) if lon is not None else math.inf
        if off > LIMIT_MILES:
            restaurant["coordinates"] = {"lat": place["lat"], "lon": place["lon"]}
            restaurant["locationCorrected"] = True
            print(f"  moved {restaurant['name']} by {off:.1f} mi to {restaurant['address']['raw']}")
        borough = {"Bronx": "The Bronx"}.get(place["borough"], place["borough"])
        if borough and borough != restaurant["borough"]:
            print(f"  {restaurant['name']}: {restaurant['neighborhood']}, {restaurant['borough']} -> {place['neighborhood']}, {borough}")
            restaurant["borough"], restaurant["neighborhood"] = borough, place["neighborhood"]
    fixes = json.loads(Path("overrides.json").read_text("utf-8")).get("location", {})
    for restaurant in restaurants:
        if fix := fixes.get(restaurant["slug"]):
            restaurant["coordinates"] = {"lat": fix["lat"], "lon": fix["lon"]}
            restaurant["locationCorrected"] = True
            print(f"  placed {restaurant['name']} by hand")
    args.data.write_text(json.dumps(dataset, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    print(f"Looked up {sum(bool(p) for p in places)} of {len(restaurants)} addresses")


if __name__ == "__main__":
    main()
