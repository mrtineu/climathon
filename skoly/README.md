# School CSV -> GeoJSON

This small script converts a CSV of schools (`skoly_output.csv`) into a GeoJSON FeatureCollection.

Output format:

- The GeoJSON is a FeatureCollection of Point features. Each feature's geometry (when present)
  is a Point with coordinates in [lon, lat] order. If coordinates are not available and geocoding is
  not enabled (or fails), the feature will have its geometry set to null and a `geocoded` property
  will be false.

Files:

- `school_generator.py` — script that reads the CSV and writes GeoJSON. It can optionally geocode
  addresses using OpenStreetMap Nominatim (see below).
- `skoly_output.csv` — example input (already in the repository).

Usage:

Basic conversion (no geocoding):

```powershell
python school_generator.py --input skoly_output.csv --output skoly_output.geojson
```

If your CSV does not contain coordinates and you want to geocode the address column (default: `adresa`):

```powershell
python school_generator.py --input skoly_output.csv --output skoly_output.geojson --geocode --verbose
```

Options of note:

- `--geocode` : enable geocoding via Nominatim when coordinates are missing.
- `--cache` : path to the geocode cache (default `geocode_cache.json`). Cache avoids repeated queries.
- `--address-field` : which CSV column to use for addresses (default `adresa`).
- `--skip-empty` : skip rows that have no address and no coordinates.

Important notes on geocoding with Nominatim:

- Respect the Nominatim usage policy and rate limits. This script enforces a 1 second delay between requests.
- Use the script sparingly for bulk geocoding or set up your own geocoding service if you need to geocode many addresses.

License / attribution:

This script uses the OpenStreetMap Nominatim search API for geocoding when enabled; if you use it,
please follow OpenStreetMap's attribution guidelines.

If you'd like, I can also:

- Add an option to write coordinates into new CSV columns.
- Attempt reverse-geocoding or use an API key-based provider.
