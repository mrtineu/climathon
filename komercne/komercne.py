"""
komercne.py

Small utility to fetch commercial POIs from OpenStreetMap (Overpass API)
and write them to a GeoJSON file. Targets include florists, barbers,
supermarkets and other shop/service types by default.

Usage examples:
  python komercne.py --place "Prague, Czech Republic" --out prague_commercial.geojson
  python komercne.py --bbox 50.06,14.24,50.12,14.40 --out bbox_commercial.geojson

Notes:
- For large areas the Overpass API may time out or reject the query. Use
  smaller bounding boxes or run queries per-tile.
- This script uses Nominatim to resolve place names into a bounding box when
  `--place` is provided.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Dict, Iterable, List, Optional, Tuple

import requests
try:
	import osmnx as ox
	OSMNX_AVAILABLE = True
except Exception:
	ox = None  # type: ignore
	OSMNX_AVAILABLE = False

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


DEFAULT_SHOP_REGEX = (
	"^(florist|supermarket|hairdresser|barber|convenience|beauty|mall|department_store|clothes|bakery|butcher|chemist|electronics)$"
)

DEFAULT_AMENITY_REGEX = "^(barber|marketplace)$"

# Lists used when osmnx is available (easier to pass as tag filters)
DEFAULT_SHOP_LIST = [
	"florist",
	"supermarket",
	"hairdresser",
	"barber",
	"convenience",
	"beauty",
	"mall",
	"department_store",
	"clothes",
	"bakery",
	"butcher",
	"chemist",
	"electronics",
]

DEFAULT_AMENITY_LIST = ["barber", "marketplace"]


def resolve_place_to_bbox(place: str) -> Tuple[float, float, float, float]:
	"""Resolve a place name via Nominatim and return bbox as minlat,minlon,maxlat,maxlon.

	Raises RuntimeError if place cannot be resolved.
	"""
	params = {"q": place, "format": "json", "limit": 1}
	headers = {"User-Agent": "komercne-osm-exporter/1.0 (contact: none)"}
	r = requests.get(NOMINATIM_URL, params=params, headers=headers, timeout=30)
	r.raise_for_status()
	data = r.json()
	if not data:
		raise RuntimeError(f"Place not found by Nominatim: {place!r}")
	item = data[0]
	bbox = item.get("boundingbox")
	# boundingbox: [south, north, west, east] or [minlat, maxlat, minlon, maxlon] as strings
	# Nominatim returns [south, north, west, east]
	south, north, west, east = map(float, bbox)
	return (south, west, north, east)


def build_overpass_query(
	bbox: Tuple[float, float, float, float],
	shop_regex: str = DEFAULT_SHOP_REGEX,
	amenity_regex: Optional[str] = DEFAULT_AMENITY_REGEX,
) -> str:
	"""Build Overpass QL to fetch nodes/ways/relations with target tags inside bbox.

	bbox: (minlat, minlon, maxlat, maxlon)
	"""
	minlat, minlon, maxlat, maxlon = bbox
	bbox_str = f"{minlat},{minlon},{maxlat},{maxlon}"

	parts: List[str] = []
	# shop tag
	parts.append(f'node["shop"~"{shop_regex}"]({bbox_str});')
	parts.append(f'way["shop"~"{shop_regex}"]({bbox_str});')
	parts.append(f'relation["shop"~"{shop_regex}"]({bbox_str});')

	if amenity_regex:
		parts.append(f'node["amenity"~"{amenity_regex}"]({bbox_str});')
		parts.append(f'way["amenity"~"{amenity_regex}"]({bbox_str});')
		parts.append(f'relation["amenity"~"{amenity_regex}"]({bbox_str});')

	q = """
[out:json][timeout:60];
(
%s
);
out center;""" % ("\n".join(parts),)
	return q


def fetch_overpass(query: str, retries: int = 3, backoff: float = 1.0) -> Dict:
	"""Fetch JSON result from Overpass API, with simple retry on failure."""
	headers = {"Accept": "application/json", "User-Agent": "komercne-osm-exporter/1.0"}
	for attempt in range(1, retries + 1):
		try:
			resp = requests.post(OVERPASS_URL, data={"data": query}, headers=headers, timeout=120)
			resp.raise_for_status()
			return resp.json()
		except Exception as exc:
			if attempt == retries:
				raise
			wait = backoff * attempt
			print(f"Overpass request failed (attempt {attempt}/{retries}): {exc}. Retrying in {wait}s...", file=sys.stderr)
			time.sleep(wait)


def fetch_with_osmnx_place(place: str, shop_list: Optional[List[str]] = None, amenity_list: Optional[List[str]] = None):
	"""Fetch POIs using osmnx.geometries_from_place and return a GeoDataFrame.

	Requires osmnx (and geopandas).
	"""
	if not OSMNX_AVAILABLE:
		raise RuntimeError("osmnx is not available")
	tags: Dict[str, Iterable[str]] = {}
	if shop_list:
		tags["shop"] = shop_list
	if amenity_list:
		tags["amenity"] = amenity_list
	# osmnx expects place name string
	gdf = ox.geometries_from_place(place, tags)
	return gdf


def fetch_with_osmnx_bbox(bbox: Tuple[float, float, float, float], shop_list: Optional[List[str]] = None, amenity_list: Optional[List[str]] = None):
	"""Fetch POIs using osmnx.geometries_from_bbox(north, south, east, west).

	bbox: (minlat, minlon, maxlat, maxlon)
	Returns GeoDataFrame.
	"""
	if not OSMNX_AVAILABLE:
		raise RuntimeError("osmnx is not available")
	minlat, minlon, maxlat, maxlon = bbox
	north = maxlat
	south = minlat
	east = maxlon
	west = minlon

	tags: Dict[str, Iterable[str]] = {}
	if shop_list:
		tags["shop"] = shop_list
	if amenity_list:
		tags["amenity"] = amenity_list
	gdf = ox.geometries_from_bbox(north, south, east, west, tags)
	return gdf


def element_to_feature(elem: Dict) -> Optional[Dict]:
	"""Convert an Overpass element (node/way/relation) into a GeoJSON Feature.

	For nodes use lat/lon, for ways/relations use 'center' if present. If no coords, return None.
	"""
	tags = elem.get("tags") or {}
	geom = None
	if elem["type"] == "node":
		lat = elem.get("lat")
		lon = elem.get("lon")
		if lat is not None and lon is not None:
			geom = {"type": "Point", "coordinates": [lon, lat]}
	else:
		center = elem.get("center")
		if center and "lat" in center and "lon" in center:
			geom = {"type": "Point", "coordinates": [center["lon"], center["lat"]]}

	if geom is None:
		return None

	props = {k: v for k, v in tags.items()}
	# include some metadata
	props.update({"osm_id": elem.get("id"), "osm_type": elem.get("type")})

	feature = {"type": "Feature", "geometry": geom, "properties": props}
	return feature


def osm_json_to_geojson(osm_data: Dict) -> Dict:
	"""Convert Overpass JSON to GeoJSON FeatureCollection."""
	elements = osm_data.get("elements", [])
	features: List[Dict] = []
	for el in elements:
		feat = element_to_feature(el)
		if feat:
			features.append(feat)

	return {"type": "FeatureCollection", "features": features}


def save_geojson(obj: Dict, path: str) -> None:
	with open(path, "w", encoding="utf-8") as fh:
		json.dump(obj, fh, ensure_ascii=False, indent=2)


def parse_bbox(s: str) -> Tuple[float, float, float, float]:
	parts = [p.strip() for p in s.split(",") if p.strip()]
	if len(parts) != 4:
		raise argparse.ArgumentTypeError("bbox must be minlat,minlon,maxlat,maxlon")
	return tuple(map(float, parts))  # type: ignore


def main(argv: Optional[List[str]] = None) -> int:
	p = argparse.ArgumentParser(description="Export commercial OSM POIs to GeoJSON")
	grp = p.add_mutually_exclusive_group(required=True)
	grp.add_argument("--place", help="Place name to resolve with Nominatim (e.g. 'Berlin, Germany')")
	grp.add_argument("--bbox", type=parse_bbox, help="Bounding box: minlat,minlon,maxlat,maxlon")
	p.add_argument("--out", required=True, help="Output GeoJSON file path")
	p.add_argument("--shop-regex", default=DEFAULT_SHOP_REGEX, help="Regex for shop values (Overpass regex)")
	p.add_argument("--amenity-regex", default=DEFAULT_AMENITY_REGEX, help="Regex for amenity values (Overpass regex)")
	p.add_argument("--pretty", action="store_true", help="Pretty-print some progress information")

	args = p.parse_args(argv)

	try:
		# If osmnx is available prefer it (uses geopandas->easier GeoJSON export).
		if OSMNX_AVAILABLE:
			if args.pretty:
				print("osmnx detected: using osmnx to fetch POIs")
			try:
				if args.place:
					if args.pretty:
						print(f"Fetching POIs for place {args.place!r} via osmnx...")
					gdf = fetch_with_osmnx_place(args.place, shop_list=DEFAULT_SHOP_LIST, amenity_list=DEFAULT_AMENITY_LIST)
				else:
					if args.pretty:
						print(f"Fetching POIs for bbox {args.bbox} via osmnx...")
					gdf = fetch_with_osmnx_bbox(args.bbox, shop_list=DEFAULT_SHOP_LIST, amenity_list=DEFAULT_AMENITY_LIST)

				# Ensure geographic CRS and write GeoJSON via geopandas
				try:
					gdf = gdf.to_crs(epsg=4326)
				except Exception:
					# if already in 4326 or no crs, ignore
					pass

				# Keep only points/centroids and properties
				# Save to GeoJSON using geopandas if available
				if hasattr(gdf, "to_file"):
					gdf.to_file(args.out, driver="GeoJSON")
				else:
					# fallback: convert to geojson-like dict
					geojson_str = gdf.to_json()
					with open(args.out, "w", encoding="utf-8") as fh:
						fh.write(geojson_str)

				if args.pretty:
					print(f"Saved GeoJSON with {len(gdf)} features to {args.out}")
				return 0
			except Exception as exc:
				print(f"osmnx fetch failed: {exc}. Falling back to Overpass query.", file=sys.stderr)

		# Fallback: use Overpass + Nominatim approach implemented above
		if args.place:
			if args.pretty:
				print(f"Resolving place {args.place!r} via Nominatim...")
			bbox = resolve_place_to_bbox(args.place)
		else:
			bbox = args.bbox  # type: ignore

		if args.pretty:
			print(f"Using bbox: {bbox}")

		query = build_overpass_query(bbox, shop_regex=args.shop_regex, amenity_regex=args.amenity_regex)
		if args.pretty:
			print("Query built; sending to Overpass API...")

		osm_json = fetch_overpass(query)
		if args.pretty:
			count = len(osm_json.get("elements", []))
			print(f"Received {count} elements from Overpass; converting to GeoJSON...")

		geo = osm_json_to_geojson(osm_json)
		save_geojson(geo, args.out)

		if args.pretty:
			print(f"Saved GeoJSON with {len(geo['features'])} features to {args.out}")
		return 0
	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		return 2


if __name__ == "__main__":
	raise SystemExit(main())

