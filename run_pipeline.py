"""
Run the whole pipeline: Bronze -> Silver -> Gold -> analysis.

    python run_pipeline.py                     # month from config.py
    python run_pipeline.py --year 2025 --month 2
    python run_pipeline.py --skip-bronze       # reuse data already in bronze/
"""
import argparse
import logging

import duckdb

import config
from bronze_ingest import run_bronze
from gold_model import run_gold
from silver_transform import run_silver


def main():
    parser = argparse.ArgumentParser(description="Flight delay & weather medallion pipeline")
    parser.add_argument("--year", type=int, default=config.YEAR)
    parser.add_argument("--month", type=int, default=config.MONTH)
    parser.add_argument("--skip-bronze", action="store_true", help="don't re-ingest raw data")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)-7s | %(message)s")

    if not args.skip_bronze:
        run_bronze(args.year, args.month)
    run_silver(args.year, args.month)
    run_gold()

    with duckdb.connect(str(config.GOLD_DB), read_only=True) as con:
        sql = (config.PROJECT_ROOT / "analysis.sql").read_text(encoding="utf-8")
        print("\nDeparture delays by weather condition at origin:\n")
        print(con.sql(sql))


if __name__ == "__main__":
    main()
