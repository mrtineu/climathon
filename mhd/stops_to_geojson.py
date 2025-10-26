#!/usr/bin/env python3
"""Convert a CSV of stops to a GeoJSON FeatureCollection.

Usage:
  python stops_to_geojson.py input.csv output.geojson

The script expects CSV columns including at least: stop_lat, stop_lon, stop_name.
stop_name becomes the feature "name" and other columns are preserved in properties
except for stop_lat/stop_lon which are used for the geometry and removed from
properties.
"""
import csv
import json
import sys
from pathlib import Path


def read_csv(path):
    # Try common encodings automatically by falling back if needed
    encodings = ("utf-8-sig", "utf-8", "latin-1")
    for enc in encodings:
        try:
            with open(path, newline='') as f_try:
                # Use default encoding from open; open() will use the system encoding
                # but csv.Sniffer/read will work for typical files. If user needs
                # explicit enc, pass a file opened with encoding.
                pass
        except Exception:
            pass
    # We'll open with utf-8-sig to strip BOM if present; fall back to latin-1 when error
    try:
        f = open(path, encoding='utf-8-sig', newline='')
    except Exception:
        f = open(path, encoding='latin-1', newline='')
    with f:
        reader = csv.DictReader(f)
        rows = list(reader)
    return rows


def to_geojson(rows):
    features = []
    for i, row in enumerate(rows):
        # Normalize keys: keep original header names
        lat_raw = row.get('stop_lat') or row.get('stop_latitude') or row.get('lat')
        lon_raw = row.get('stop_lon') or row.get('stop_longitude') or row.get('lon')
        if lat_raw is None or lon_raw is None:
            # skip rows with missing coordinates
            continue
        try:
            lat = float(lat_raw)
            lon = float(lon_raw)
        except Exception:
            # skip invalid coordinates
            continue

        # Prepare properties: copy everything except lat/lon
        props = dict(row)
        # Feature 'name' should be the stop_name (if present)
        name = props.get('stop_name') or props.get('name')
        if 'stop_lat' in props:
            props.pop('stop_lat', None)
        if 'stop_lon' in props:
            props.pop('stop_lon', None)
        # Also pop common alternate names if present
        props.pop('lat', None)
        props.pop('lon', None)
        props.pop('stop_latitude', None)
        props.pop('stop_longitude', None)

        # Keep values as strings (CSV), but attempt to convert numeric-looking fields? Keep simple.
        feature = {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [lon, lat]
            },
            "properties": props
        }
        if name:
            feature['properties']['name'] = name

        features.append(feature)

    return {
        "type": "FeatureCollection",
        "features": features
    }


def write_geojson(obj, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def main(argv):
    if len(argv) < 3:
        print("Usage: python stops_to_geojson.py input.csv output.geojson")
        return 2
    inp = Path(argv[1])
    out = Path(argv[2])
    if not inp.exists():
        print(f"Input file not found: {inp}")
        return 2
    rows = read_csv(inp)
    geo = to_geojson(rows)
    write_geojson(geo, out)
    print(f"Wrote {len(geo['features'])} features to {out}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
