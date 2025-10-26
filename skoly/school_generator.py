"""Generate GeoJSON from a CSV of schools.

Reads `skoly_output.csv` (or a file supplied via --input) and writes a GeoJSON FeatureCollection
to `skoly_output.geojson` (or a file supplied via --output).

The output is a FeatureCollection whose features are Point geometries (when coordinates are
available or are obtained via geocoding). Coordinates are written in GeoJSON order: [lon, lat].

If latitude/longitude columns exist (named 'lat'/'lon' or 'latitude'/'longitude') the script will
use them. Otherwise, when run with --geocode, it will geocode addresses using the OpenStreetMap
Nominatim search API (cached to avoid repeated calls). Geocoding is optional and uses a polite
rate-limit (1s between requests) and a cache file.

Usage examples:
	python school_generator.py --input skoly_output.csv --output skoly_output.geojson
	python school_generator.py --input skoly_output.csv --output skoly_output.geojson --geocode

Notes:
	- If you use --geocode, respect Nominatim terms of service and rate limits.
	- This script uses only the Python standard library (no extra packages required).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple, Any


def load_csv(path: Path) -> Tuple[list, list]:
	"""Read CSV and return (fieldnames, rows_as_dicts)."""
	with path.open("r", encoding="utf-8-sig", newline="") as fh:
		reader = csv.DictReader(fh)
		rows = [r for r in reader]
		return reader.fieldnames or [], rows


def find_coords(row: Dict[str, str]) -> Optional[Tuple[float, float]]:
	"""Try to find numeric coordinates in the row using common column names.

	Returns (lon, lat) tuple if found (GeoJSON ordering), else None.
	"""
	# common names
	candidates = [
		("lon", "lat"),
		("longitude", "latitude"),
		("x", "y"),
	]
	for lon_key, lat_key in candidates:
		if lon_key in row and lat_key in row:
			lon = row.get(lon_key)
			lat = row.get(lat_key)
			try:
				return float(lon), float(lat)
			except Exception:
				continue
	return None


def geocode_address(address: str, user_agent: str = "school-generator/1.0") -> Optional[Tuple[float, float]]:
	"""Geocode a free-form address string using Nominatim; returns (lon, lat) or None.

	This function is intentionally minimal (no retries beyond simple failure handling).
	"""
	if not address or address.strip() == "":
		return None
	base = "https://nominatim.openstreetmap.org/search"
	q = urllib.parse.urlencode({"q": address, "format": "json", "limit": 1})
	url = f"{base}?{q}"
	req = urllib.request.Request(url, headers={"User-Agent": user_agent})
	try:
		with urllib.request.urlopen(req, timeout=20) as resp:
			raw = resp.read().decode("utf-8")
			data = json.loads(raw)
			if not data:
				return None
			item = data[0]
			lon = float(item["lon"])  # lon then lat
			lat = float(item["lat"])
			return lon, lat
	except Exception:
		return None


def load_cache(path: Path) -> Dict[str, Any]:
	if not path.exists():
		return {}
	try:
		with path.open("r", encoding="utf-8") as fh:
			return json.load(fh)
	except Exception:
		return {}


def save_cache(path: Path, cache: Dict[str, Any]) -> None:
	tmp = path.with_suffix(path.suffix + ".tmp")
	with tmp.open("w", encoding="utf-8") as fh:
		json.dump(cache, fh, ensure_ascii=False, indent=2)
	tmp.replace(path)


def build_feature(row: Dict[str, str], lonlat: Optional[Tuple[float, float]]) -> Dict[str, Any]:
	props: Dict[str, Any] = {}
	# copy all columns into properties, but try to convert numeric-looking values
	for k, v in row.items():
		if v is None:
			props[k] = None
			continue
		s = v.strip()
		# try integer
		if s == "":
			props[k] = None
			continue
		if s.isdigit():
			try:
				props[k] = int(s)
				continue
			except Exception:
				pass
		# try float
		try:
			f = float(s.replace(',', '.'))
			props[k] = f
			continue
		except Exception:
			pass
		props[k] = v

	feature = {
		"type": "Feature",
		"properties": props,
		"geometry": None,
	}
	if lonlat is not None:
		lon, lat = lonlat
		feature["geometry"] = {"type": "Point", "coordinates": [lon, lat]}
		feature["properties"]["geocoded"] = True
	else:
		feature["properties"]["geocoded"] = False
	return feature


def create_geojson(features: list) -> Dict[str, Any]:
	return {"type": "FeatureCollection", "features": features}


def main(argv: Optional[list] = None) -> int:
	parser = argparse.ArgumentParser(description="Create GeoJSON from school CSV")
	parser.add_argument("--input", "-i", type=Path, default=Path("skoly_output.csv"), help="input CSV path")
	parser.add_argument("--output", "-o", type=Path, default=Path("skoly_output.geojson"), help="output GeoJSON path")
	parser.add_argument("--geocode", action="store_true", help="Geocode addresses via Nominatim when no coordinates are present")
	parser.add_argument("--cache", type=Path, default=Path("geocode_cache.json"), help="geocoding cache file")
	parser.add_argument("--address-field", type=str, default="adresa", help="CSV column to use for address (default: 'adresa')")
	parser.add_argument("--skip-empty", action="store_true", help="Skip rows with empty address and no coordinates")
	parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
	args = parser.parse_args(argv)

	if not args.input.exists():
		print(f"Input CSV not found: {args.input}")
		return 2

	fieldnames, rows = load_csv(args.input)
	if args.verbose:
		print(f"Read {len(rows)} rows, fields: {fieldnames}")

	cache = load_cache(args.cache) if args.geocode else {}
	features = []
	user_agent = "school-generator/1.0 (github.com)"

	for idx, row in enumerate(rows, start=1):
		# detect coordinates in row
		coords = find_coords(row)

		address = (row.get(args.address_field) or "").strip()

		if coords is None and args.geocode and address:
			# check cache first
			if address in cache and cache[address] is not None:
				coords = tuple(cache[address])
				if args.verbose:
					print(f"Cache hit for [{address}] -> {coords}")
			else:
				if args.verbose:
					print(f"Geocoding [{address}] ({idx}/{len(rows)})...")
				got = geocode_address(address, user_agent=user_agent)
				# respect polite rate-limit
				time.sleep(1.0)
				if got is not None:
					coords = got
					cache[address] = list(got)
				else:
					cache[address] = None

		if coords is None and args.skip_empty:
			# skip row when there's no coords and no address to geocode
			if not address:
				if args.verbose:
					print(f"Skipping row {idx} because no address and no coords")
				continue

		feature = build_feature(row, coords)
		features.append(feature)

	geo = create_geojson(features)
	# write output
	args.output.parent.mkdir(parents=True, exist_ok=True)
	with args.output.open("w", encoding="utf-8") as fh:
		json.dump(geo, fh, ensure_ascii=False, indent=2)

	if args.geocode:
		try:
			save_cache(args.cache, cache)
			if args.verbose:
				print(f"Saved geocode cache to {args.cache}")
		except Exception as e:
			print(f"Warning: failed to save cache: {e}")

	print(f"Wrote GeoJSON with {len(features)} features to: {args.output}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())

