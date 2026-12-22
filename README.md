# Flight Delay Medallion Pipeline

A batch data pipeline in Python that joins U.S. airline on-time performance data with hourly weather at each departure airport. It is organized as a **medallion architecture** (Bronze / Silver / Gold) and models the result as a **star schema** in DuckDB.

**Question it answers:** how does the weather at the departure airport affect delays and cancellations?

## Architecture

```mermaid
flowchart LR
    BTS[BTS on-time flights<br/>CSV zip] --> B
    OA[OurAirports<br/>airports.csv] --> B
    OM[Open-Meteo API<br/>hourly weather JSON] --> B
    B[(Bronze<br/>raw files, unchanged)] --> S[(Silver<br/>cleaned, UTC, joined<br/>Parquet)]
    S --> G[(Gold<br/>star schema<br/>DuckDB)]
    G --> A[analysis.sql]
```

| Layer | What happens | Output |
|---|---|---|
| **Bronze** | Raw files stored exactly as received, partitioned by `year=/month=` | zip, CSV, JSON |
| **Silver** | Column selection, type fixes, deduplication, local time → UTC conversion, weather JSON flattened, each flight joined to the weather at its departure airport and hour | Parquet |
| **Gold** | Star schema built with SQL: `fact_flight` + date, airport, carrier and weather dimensions | DuckDB |

## Results (January 2025)

| Step | Result |
|---|---|
| Raw BTS rows (all U.S. flights) | 539,747 |
| Flights departing from the 6 selected airports | 114,331 |
| Flights matched to a weather hour | 99.2% |

The 0.8% without weather are mostly late-evening flights on January 31: once converted to UTC, their departure falls on February 1, outside the downloaded weather range.

## Design decisions

- **Departures only:** weather is joined at the departure airport, so only flights departing from the selected airports are kept.
- **Everything in UTC:** BTS times are local to each airport, so they are converted to UTC before being joined with the UTC weather data.
- **Left join:** every flight is kept, even without a weather match, so no data is lost silently; the match rate is checked instead.
- **Idempotent:** each layer overwrites its own output, so re-running a month gives the same result with no duplicates.

## Data quality checks

The pipeline stops if any check fails:
- Silver flights are not empty, unique on their natural key, and have no nulls in key columns
- Weather is unique per airport and hour
- At least 95% of flights are matched to a weather hour
- Every Silver flight lands in `fact_flight` (no rows lost in the Gold joins)

## How to run (Windows)

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
mkdir data\landing
```

1. Download one month of flight data from [BTS TranStats](https://transtats.bts.gov/DatabaseInfo.asp?QO_VQ=EFD): **Reporting Carrier On-Time Performance (1987-present)** → Download → Year 2025, Period January → tick **Prezipped File** → Download.
2. Put the zip (unrenamed) in `data\landing\`.
3. Run:

```powershell
python run_pipeline.py                 # Bronze -> Silver -> Gold -> analysis
python run_pipeline.py --skip-bronze   # reuse the raw data already ingested
python -m pytest                       # unit tests
```

The month and airports are set in `config.py`. The `data/` folder is not in the repository; the pipeline recreates it.

## Data sources
- [BTS Reporting Carrier On-Time Performance](https://transtats.bts.gov/DatabaseInfo.asp?QO_VQ=EFD) (public, U.S. Department of Transportation)
- [OurAirports](https://ourairports.com/data/) (public domain)
- [Open-Meteo Historical Weather API](https://open-meteo.com/) (free, no key)

Only public data is used.

## Tech stack
Python, pandas, pyarrow (Parquet), DuckDB (SQL), requests, pytest, logging

## Roadmap
- [x] Bronze, Silver and Gold layers with pandas and DuckDB
- [x] Data quality checks and unit tests
- [ ] Port the transformations to PySpark
- [ ] Store Silver and Gold as Delta Lake tables