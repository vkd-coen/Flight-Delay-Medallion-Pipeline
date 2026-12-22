"""
Gold layer: model Silver data as a star schema in DuckDB.

  fact_flight            one row per flight: delays, flags, distance, weather measures
  dim_date               calendar attributes (weekday, weekend...)
  dim_airport            airport name, city, country, coordinates (origin and destination)
  dim_carrier            carrier code and name
  dim_weather_condition  Clear / Cloudy / Rain / Snow / ...

Tables are rebuilt with CREATE OR REPLACE on each run, so the step is idempotent.
"""
import logging

import duckdb
import pandas as pd

import config
import quality

log = logging.getLogger("gold")

GOLD_SQL = """
CREATE OR REPLACE TABLE dim_date AS
SELECT DISTINCT
    CAST(strftime(flight_date, '%Y%m%d') AS INTEGER) AS date_key,
    CAST(flight_date AS DATE)                        AS full_date,
    year(flight_date)                                AS year,
    month(flight_date)                               AS month,
    day(flight_date)                                 AS day,
    dayname(flight_date)                             AS day_name,
    isodow(flight_date) IN (6, 7)                    AS is_weekend
FROM silver_flights;

CREATE OR REPLACE TABLE dim_carrier AS
SELECT
    ROW_NUMBER() OVER (ORDER BY f.carrier_code) AS carrier_key,
    f.carrier_code,
    COALESCE(n.carrier_name, f.carrier_code)    AS carrier_name
FROM (SELECT DISTINCT carrier_code FROM silver_flights) f
LEFT JOIN carrier_names n USING (carrier_code);

CREATE OR REPLACE TABLE dim_airport AS
SELECT
    ROW_NUMBER() OVER (ORDER BY c.iata_code) AS airport_key,
    c.iata_code,
    a.airport_name, a.city, a.country, a.latitude, a.longitude
FROM (SELECT origin AS iata_code FROM silver_flights
      UNION SELECT dest FROM silver_flights) c
LEFT JOIN silver_airports a USING (iata_code);

CREATE OR REPLACE TABLE dim_weather_condition AS
SELECT
    ROW_NUMBER() OVER (ORDER BY condition) AS weather_condition_key,
    condition
FROM (SELECT DISTINCT COALESCE(weather_category, 'Unknown') AS condition FROM silver_flights);

CREATE OR REPLACE TABLE fact_flight AS
SELECT
    ROW_NUMBER() OVER (ORDER BY f.sched_dep_utc, f.carrier_code, f.flight_number) AS flight_key,
    CAST(strftime(f.flight_date, '%Y%m%d') AS INTEGER) AS date_key,
    c.carrier_key,
    o.airport_key              AS origin_airport_key,
    d.airport_key              AS dest_airport_key,
    w.weather_condition_key,
    f.flight_number,
    f.sched_dep_utc,
    f.dep_delay_min,
    f.arr_delay_min,
    f.dep_delay_min >= 15      AS is_dep_delayed_15,
    f.cancelled,
    f.diverted,
    f.distance_miles,
    f.weather_delay_min,
    f.temp_c, f.precip_mm, f.snowfall_cm, f.wind_kmh
FROM silver_flights f
JOIN dim_carrier c           ON c.carrier_code = f.carrier_code
JOIN dim_airport o           ON o.iata_code = f.origin
JOIN dim_airport d           ON d.iata_code = f.dest
JOIN dim_weather_condition w ON w.condition = COALESCE(f.weather_category, 'Unknown');
"""


def build_gold(con, silver_flights, silver_airports):
    """Register Silver DataFrames in DuckDB, then build the star schema with SQL."""
    carrier_names = pd.DataFrame(list(config.CARRIER_NAMES.items()), columns=["carrier_code", "carrier_name"])
    con.register("silver_flights", silver_flights)
    con.register("silver_airports", silver_airports)
    con.register("carrier_names", carrier_names)
    con.execute(GOLD_SQL)


def check_gold(con, expected_rows):
    """Every Silver flight must land in the fact table (no row lost in the joins)."""
    fact_rows = con.execute("SELECT COUNT(*) FROM fact_flight").fetchone()[0]
    if fact_rows != expected_rows:
        raise quality.DataQualityError(f"gold.fact_flight: {fact_rows} rows, expected {expected_rows}")
    log.info("[OK] gold.fact_flight: %d rows, matches Silver", fact_rows)


def run_gold():
    log.info("=== Gold ===")
    # Read every Silver month (year=/month= folders) so Gold covers all loaded data
    silver_flights = pd.read_parquet(config.SILVER_DIR / "flights_weather")
    silver_flights = silver_flights.drop(columns=["year", "month"], errors="ignore")
    silver_airports = pd.read_parquet(config.SILVER_DIR / "airports.parquet")

    config.GOLD_DIR.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(config.GOLD_DB)) as con:
        build_gold(con, silver_flights, silver_airports)
        check_gold(con, len(silver_flights))
        for table in ["fact_flight", "dim_date", "dim_airport", "dim_carrier", "dim_weather_condition"]:
            n = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            log.info("%-22s %8d rows", table, n)
    log.info("=== Gold complete -> %s ===", config.GOLD_DB)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)s | %(message)s")
    run_gold()
