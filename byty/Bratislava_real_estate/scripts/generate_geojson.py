#!/usr/bin/env python3
"""
Read all *_full.json files in data/ and produce data/real_estate.geojson
Properties for each feature: name, price, size_m2, address, rooms_count, listing_id, url
Geometry: Point(longitude, latitude) if available, otherwise null
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
OUT_FILE = DATA_DIR / "real_estate.geojson"


def extract_feature(data):
    # properties to extract with fallback chains
    listing_id = data.get("listing_id")
    title = data.get("title") or data.get("product", {}).get("name")

    # price: try top-level price.value, then product.offers.price
    price = None
    p = data.get("price")
    if isinstance(p, dict):
        price = p.get("value")
    if price is None:
        try:
            price = data.get("product", {}).get("offers", {}).get("price")
        except Exception:
            price = None
    # cast numeric if possible
    try:
        if price is not None:
            price = float(price)
    except Exception:
        price = None

    # size in m2
    size = data.get("floor_size_m2")
    if size is None:
        # try features
        features = data.get("features", {})
        size = features.get("Úžitková plocha") or features.get("Úžitková plocha ")
        try:
            if size is not None:
                size = float(str(size).split()[0])
        except Exception:
            size = None

    # address string
    addr = None
    address = data.get("address") or {}
    if address:
        parts = []
        for k in ("street", "streetAddress", "locality", "addressLocality", "region", "addressRegion"):
            v = address.get(k) or (address.get(k.replace('streetAddress','street')) if 'streetAddress' in k else None)
            if v:
                parts.append(str(v))
        addr = ", ".join(dict.fromkeys([p for p in parts if p])) or None

    if not addr:
        # fallback to product.address
        prod_addr = data.get("product", {}).get("address", {})
        if prod_addr:
            parts = [prod_addr.get(k) for k in ("streetAddress", "addressLocality", "addressRegion") if prod_addr.get(k)]
            addr = ", ".join(parts) or None

    # rooms count
    rooms = None
    features = data.get("features") or {}
    rooms_raw = features.get("Počet izieb / miestností") or features.get("Počet izieb") or data.get("basic_info", {}).get("Druh")
    if rooms_raw:
        # try to parse int from string
        try:
            rooms = int(str(rooms_raw).strip().split()[0])
        except Exception:
            # maybe the field is like '2 izbový byt' -> find leading number
            import re
            m = re.search(r"(\d+)", str(rooms_raw))
            if m:
                rooms = int(m.group(1))

    # coordinates
    lon = lat = None
    coords = data.get("coordinates") or {}
    if isinstance(coords, dict):
        lat = coords.get("latitude") or (coords.get("location", {}).get("coordinates", [None, None])[1] if coords.get("location") else None)
        lon = coords.get("longitude") or (coords.get("location", {}).get("coordinates", [None, None])[0] if coords.get("location") else None)
    if lat is None or lon is None:
        # try nested product or other keys
        prod_coords = data.get("product", {}).get("geo") or data.get("product", {}).get("coordinates")
        if isinstance(prod_coords, dict):
            lat = prod_coords.get("latitude")
            lon = prod_coords.get("longitude")

    try:
        if lat is not None:
            lat = float(lat)
        if lon is not None:
            lon = float(lon)
    except Exception:
        lat = lon = None

    props = {
        "listing_id": listing_id,
        "name": title,
        "price": price,
        "size_m2": size,
        "address": addr,
        "rooms_count": rooms,
        "source": data.get("url")
    }

    geom = None
    if lat is not None and lon is not None:
        geom = {"type": "Point", "coordinates": [lon, lat]}

    return {"type": "Feature", "geometry": geom, "properties": props}


def main():
    files = sorted(DATA_DIR.glob("*_full.json"))
    features = []
    total = 0
    for f in files:
        total += 1
        try:
            with f.open(encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception as e:
            print(f"Skipping {f.name}: failed to load JSON: {e}")
            continue
        feat = extract_feature(data)
        features.append(feat)

    fc = {"type": "FeatureCollection", "features": features}

    with OUT_FILE.open("w", encoding="utf-8") as out:
        json.dump(fc, out, ensure_ascii=False, indent=2)

    print(f"Processed {len(features)} features from {total} files. Output written to {OUT_FILE}")


if __name__ == "__main__":
    main()
