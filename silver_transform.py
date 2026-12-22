"""
Silver layer: clean, conform and join Bronze data. Output is Parquet.

  flights  -> rename columns, fix types, remove duplicates, keep our airports,
              convert scheduled departure from local time to UTC
  weather  -> flatten the raw JSON into one row per airport per hour (UTC)
  airports -> keep the useful columns for airports with an IATA code
  join     -> each flight gets the weather at its origin airport
              in the hour of its scheduled departure
"""
import json
import logging
import zipfile

import pandas as pd

import config
import quality

log = logging.getLogger("silver")

# BTS column -> our column name. Only these columns are read (the file has ~110).
FLIGHT_COLUMNS = {
    "FlightDate": "flight_date",
    "Reporting_Airline": "carrier_code",
    "Flight_Number_Reporting_Airline": "flight_number",
    "Origin": "origin",
    "Dest": "dest",
    "CRSDepTime": "sched_dep_hhmm",   # scheduled departure, local time, "hhmm"
    "DepDelay": "dep_delay_min",
    "ArrDelay": "arr_delay_min",
    "Cancelled": "cancelled",
    "Diverted": "diverted",
    "Distance": "distance_miles",
    "WeatherDelay": "weather_delay_min",
}
FLIGHT_KEY = ["flight_date", "carrier_code", "flight_number", "origin", "sched_dep_hhmm"]

WEATHER_COLUMNS = {
    "time": "weather_hour_utc",
    "temperature_2m": "temp_c",
    "precipitation": "precip_mm",
    "snowfall": "snowfall_cm",
    "wind_speed_10m": "wind_kmh",
}


# =============== Helpers (small, pure functions = easy to test) ===============
def hhmm_to_timedelta(hhmm):
    """'0605' -> 6h05m, '5' -> 0h05m, '2400' -> 24h (midnight of the next day)."""
    s = hhmm.astype("string").str.strip().str.zfill(4)
    hours = pd.to_numeric(s.str[:2], errors="coerce")
    minutes = pd.to_numeric(s.str[2:], errors="coerce")
    return pd.to_timedelta(hours, unit="h") + pd.to_timedelta(minutes, unit="m")


def local_to_utc(local_times, tz):
    """Attach a time zone to naive local times, then convert them to UTC."""
    aware = local_times.dt.tz_localize(tz, ambiguous="NaT", nonexistent="shift_forward")
    return aware.dt.tz_convert("UTC").astype("datetime64[us, UTC]")


def weather_category(code):
    """Group WMO weather codes (used by Open-Meteo) into readable categories."""
    if pd.isna(code):
        return "Unknown"
    code = int(code)
    if code == 0:
        return "Clear"
    if code <= 3:
        return "Cloudy"
    if code in (45, 48):
        return "Fog"
    if 51 <= code <= 57:
        return "Drizzle"
    if 61 <= code <= 67 or 80 <= code <= 82:
        return "Rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "Snow"
    if code >= 95:
        return "Thunderstorm"
    return "Other"


# =============== Flights ===============
def read_bts_zip(zip_path):
    """Read the CSV inside a BTS zip (the zip also holds a readme)."""
    with zipfile.ZipFile(zip_path) as zf:
        csv_name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(csv_name) as f:
            return pd.read_csv(
                f,
                usecols=list(FLIGHT_COLUMNS),
                dtype={"CRSDepTime": "string"},  # keep leading zeros like "0605"
                low_memory=False,
            )


def clean_flights(raw, airports=None):
    airports = airports or config.AIRPORTS
    df = raw.rename(columns=FLIGHT_COLUMNS)
    df = df[df["origin"].isin(airports)].copy()

    df["flight_date"] = pd.to_datetime(df["flight_date"], errors="coerce")
    df["flight_number"] = pd.to_numeric(df["flight_number"], errors="coerce").astype("Int64")
    for col in ["dep_delay_min", "arr_delay_min", "distance_miles", "weather_delay_min"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")  # cancelled flights keep NaN delays
    for col in ["cancelled", "diverted"]:
        df[col] = df[col].fillna(0).astype(float).astype(bool)  # BTS stores 1.00 / 0.00

    df = df.dropna(subset=["flight_date", "sched_dep_hhmm"])
    df = df.drop_duplicates(subset=FLIGHT_KEY)

    # Local scheduled departure -> UTC, one airport (= one time zone) at a time
    df["sched_dep_local"] = df["flight_date"] + hhmm_to_timedelta(df["sched_dep_hhmm"])
    parts = [
        local_to_utc(df.loc[idx, "sched_dep_local"], config.AIRPORT_TIMEZONES[airport])
        for airport, idx in df.groupby("origin").groups.items()
    ]
    df["sched_dep_utc"] = pd.concat(parts) if parts else pd.Series(dtype="datetime64[us, UTC]")
    df["weather_hour_utc"] = df["sched_dep_utc"].dt.floor("h")
    return df.reset_index(drop=True)


# =============== Weather ===============
def flatten_weather(raw_json, iata):
    """Open-Meteo JSON (lists per variable) -> one row per hour."""
    df = pd.DataFrame(raw_json["hourly"]).rename(columns=WEATHER_COLUMNS)
    df["weather_hour_utc"] = pd.to_datetime(df["weather_hour_utc"], utc=True).astype("datetime64[us, UTC]")
    df.insert(0, "origin", iata)
    df["weather_category"] = df["weather_code"].map(weather_category)
    return df


def load_weather(year, month):
    folder = config.partition(config.BRONZE_DIR / "weather", year, month, create=False)
    frames = [
        flatten_weather(json.loads(f.read_text(encoding="utf-8")), f.stem)
        for f in sorted(folder.glob("*.json"))
    ]
    return pd.concat(frames, ignore_index=True)


# =============== Airports ===============
def clean_airports(raw):
    df = raw[["iata_code", "name", "municipality", "iso_country", "latitude_deg", "longitude_deg"]]
    df = df.dropna(subset=["iata_code"]).drop_duplicates(subset=["iata_code"])
    return df.rename(columns={
        "name": "airport_name", "municipality": "city", "iso_country": "country",
        "latitude_deg": "latitude", "longitude_deg": "longitude",
    }).reset_index(drop=True)


# =============== Join ===============
def join_flights_weather(flights, weather):
    """Left join: every flight is kept, even if its weather hour is missing."""
    return flights.merge(weather, on=["origin", "weather_hour_utc"], how="left", validate="many_to_one")


# =============== Run ===============
def run_silver(year=config.YEAR, month=config.MONTH):
    log.info("=== Silver: %d-%02d ===", year, month)

    zip_folder = config.partition(config.BRONZE_DIR / "flights", year, month, create=False)
    raw_flights = read_bts_zip(next(zip_folder.glob("*.zip")))
    flights = clean_flights(raw_flights)
    log.info("Flights: %d raw rows -> %d clean rows from %s", len(raw_flights), len(flights), config.AIRPORTS)
    quality.check_not_empty(flights, "silver.flights")
    quality.check_unique(flights, FLIGHT_KEY, "silver.flights")
    quality.check_no_nulls(flights, ["sched_dep_utc", "carrier_code", "origin", "dest"], "silver.flights")

    weather = load_weather(year, month)
    quality.check_unique(weather, ["origin", "weather_hour_utc"], "silver.weather")

    joined = join_flights_weather(flights, weather)
    quality.check_min_rate(
        joined["weather_code"].notna().sum(), len(joined),
        config.MIN_WEATHER_MATCH_RATE, "silver.weather_match_rate",
    )

    airports = clean_airports(pd.read_csv(config.BRONZE_DIR / "airports" / "airports.csv", low_memory=False))

    # Write Parquet. Overwriting the month's file keeps the step idempotent.
    out = config.partition(config.SILVER_DIR / "flights_weather", year, month)
    joined.to_parquet(out / "data.parquet", index=False)
    airports.to_parquet(config.SILVER_DIR / "airports.parquet", index=False)
    log.info("=== Silver complete: %d rows -> %s ===", len(joined), out)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)s | %(message)s")
    run_silver()
