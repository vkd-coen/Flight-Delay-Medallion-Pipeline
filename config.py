"""Central settings for the flight delay & weather pipeline."""
from pathlib import Path

# ---------- Folders ----------
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
LANDING_DIR = DATA_DIR / "landing"   # where you drop manually downloaded files
BRONZE_DIR = DATA_DIR / "bronze"     # raw copies, never modified
SILVER_DIR = DATA_DIR / "silver"     # cleaned, conformed, joined (Parquet)
GOLD_DIR = DATA_DIR / "gold"         # star schema (DuckDB)
GOLD_DB = GOLD_DIR / "flights.duckdb"

# ---------- Scope (start small) ----------
YEAR = 2025
MONTH = 1

# Origin airports we fetch weather for, with their IANA time zones.
# BTS times are local to each airport, so Silver needs these to convert to UTC.
AIRPORT_TIMEZONES = {
    "ATL": "America/New_York",
    "ORD": "America/Chicago",
    "DFW": "America/Chicago",
    "DEN": "America/Denver",
    "JFK": "America/New_York",
    "BOS": "America/New_York",
}
AIRPORTS = list(AIRPORT_TIMEZONES)

# Carrier codes -> names (BTS files only contain the codes).
CARRIER_NAMES = {
    "AA": "American Airlines", "DL": "Delta Air Lines", "UA": "United Airlines",
    "WN": "Southwest Airlines", "B6": "JetBlue Airways", "AS": "Alaska Airlines",
    "NK": "Spirit Airlines", "F9": "Frontier Airlines", "G4": "Allegiant Air",
    "HA": "Hawaiian Airlines", "OO": "SkyWest Airlines", "YX": "Republic Airways",
    "MQ": "Envoy Air", "9E": "Endeavor Air", "OH": "PSA Airlines",
}

# ---------- Sources ----------
AIRPORTS_CSV_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
OPEN_METEO_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY_WEATHER_VARS = [
    "temperature_2m",
    "precipitation",
    "snowfall",
    "wind_speed_10m",
    "weather_code",
]

# ---------- Data quality thresholds ----------
MIN_WEATHER_MATCH_RATE = 0.95  # share of flights that must find their weather hour


def partition(base_dir, year, month, create=True):
    """Return a folder like base_dir/year=2025/month=01/ (Hive-style partition)."""
    path = Path(base_dir) / f"year={year}" / f"month={month:02d}"
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path
