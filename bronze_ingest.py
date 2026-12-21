"""
Bronze layer: copy raw data into data/bronze/ exactly as received.

Sources:
  1. BTS on-time flights  -> manually downloaded zip, dropped in data/landing/
  2. OurAirports          -> airports.csv downloaded from the web
  3. Open-Meteo weather   -> one raw JSON response per airport for the month

Nothing here cleans or changes the data. Re-running overwrites the same
files, so the step is idempotent (no duplicates).
"""
import calendar
import json
import logging
import shutil

import pandas as pd
import requests

import config

log = logging.getLogger("bronze")


# --------------- 1. Flights (BTS) ---------------
def find_bts_file(year, month):
    """Find the BTS prezipped file for this month in landing/.

    BTS names files like ..._2025_1.zip. We match the exact ending so that
    month 1 does not also match _2025_10, _2025_11 or _2025_12.
    """
    suffix = f"_{year}_{month}.zip"
    matches = [f for f in config.LANDING_DIR.glob("*.zip") if f.name.lower().endswith(suffix)]
    if not matches:
        raise FileNotFoundError(
            f"No BTS file ending in '{suffix}' in {config.LANDING_DIR}. "
            "Download it from TranStats and put it there first."
        )
    return matches[0]


def ingest_flights(year, month):
    """Copy the BTS zip unchanged into bronze/flights/year=/month=/."""
    source = find_bts_file(year, month)
    target_dir = config.partition(config.BRONZE_DIR / "flights", year, month)
    shutil.copy2(source, target_dir / source.name)
    log.info("Flights: copied %s (%.1f MB)", source.name, source.stat().st_size / 1e6)


# --------------- 2. Airports (OurAirports) ---------------
def ingest_airports():
    """Download the airports reference file as-is."""
    target_dir = config.BRONZE_DIR / "airports"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "airports.csv"

    response = requests.get(config.AIRPORTS_CSV_URL, timeout=60)
    response.raise_for_status()
    target.write_bytes(response.content)
    log.info("Airports: saved %s (%.1f MB)", target.name, len(response.content) / 1e6)
    return target


def lookup_coordinates(airports_csv, iata_codes):
    """Read lat/lon for our airports (reading only; the raw file is not modified)."""
    df = pd.read_csv(airports_csv, usecols=["iata_code", "latitude_deg", "longitude_deg"])
    df = df[df["iata_code"].isin(iata_codes)]
    missing = set(iata_codes) - set(df["iata_code"])
    if missing:
        log.warning("No coordinates found for: %s", sorted(missing))
    return df.set_index("iata_code")[["latitude_deg", "longitude_deg"]].to_dict("index")


# --------------- 3. Weather (Open-Meteo) ---------------
def ingest_weather(year, month, coordinates):
    """Save one raw JSON response per airport: hourly weather in UTC."""
    last_day = calendar.monthrange(year, month)[1]
    target_dir = config.partition(config.BRONZE_DIR / "weather", year, month)

    for iata, coords in coordinates.items():
        params = {
            "latitude": coords["latitude_deg"],
            "longitude": coords["longitude_deg"],
            "start_date": f"{year}-{month:02d}-01",
            "end_date": f"{year}-{month:02d}-{last_day}",
            "hourly": ",".join(config.HOURLY_WEATHER_VARS),
            "timezone": "GMT",  # UTC: flight times are converted to UTC in Silver
        }
        response = requests.get(config.OPEN_METEO_URL, params=params, timeout=60)
        response.raise_for_status()

        data = response.json()
        target = target_dir / f"{iata}.json"
        target.write_text(json.dumps(data), encoding="utf-8")
        log.info("Weather: saved %s (%d hourly records)", target.name, len(data["hourly"]["time"]))


# --------------- Run ---------------
def run_bronze(year=config.YEAR, month=config.MONTH):
    log.info("=== Bronze: %d-%02d ===", year, month)
    ingest_flights(year, month)
    airports_csv = ingest_airports()
    coordinates = lookup_coordinates(airports_csv, config.AIRPORTS)
    ingest_weather(year, month, coordinates)
    log.info("=== Bronze complete ===")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)s | %(message)s")
    run_bronze()
