import pandas as pd
import pytest

import quality
from silver_transform import (
    clean_flights,
    flatten_weather,
    hhmm_to_timedelta,
    join_flights_weather,
    local_to_utc,
    weather_category,
)


# ---------- hhmm parsing ----------
def test_hhmm_handles_padding_midnight_and_missing():
    result = hhmm_to_timedelta(pd.Series(["0605", "5", "2400", None]))
    assert result[0] == pd.Timedelta(hours=6, minutes=5)
    assert result[1] == pd.Timedelta(minutes=5)
    assert result[2] == pd.Timedelta(hours=24)   # midnight of the next day
    assert pd.isna(result[3])


# ---------- time zones ----------
def test_denver_local_time_converts_to_utc():
    # January = Mountain Standard Time, UTC-7
    local = pd.Series(pd.to_datetime(["2025-01-15 14:35"]))
    utc = local_to_utc(local, "America/Denver")
    assert utc[0] == pd.Timestamp("2025-01-15 21:35", tz="UTC")


# ---------- weather ----------
@pytest.mark.parametrize("code, expected", [
    (0, "Clear"), (3, "Cloudy"), (45, "Fog"), (53, "Drizzle"),
    (63, "Rain"), (81, "Rain"), (73, "Snow"), (95, "Thunderstorm"), (None, "Unknown"),
])
def test_weather_category(code, expected):
    assert weather_category(code) == expected


def sample_weather_json():
    return {"hourly": {
        "time": ["2025-01-15T21:00", "2025-01-15T22:00"],
        "temperature_2m": [-3.0, -4.0],
        "precipitation": [0.4, 0.0],
        "snowfall": [0.3, 0.0],
        "wind_speed_10m": [20.0, 15.0],
        "weather_code": [73, 3],
    }}


def test_flatten_weather_gives_one_row_per_hour():
    df = flatten_weather(sample_weather_json(), "DEN")
    assert len(df) == 2
    assert (df["origin"] == "DEN").all()
    assert df.loc[0, "weather_category"] == "Snow"
    assert str(df["weather_hour_utc"].dt.tz) == "UTC"


# ---------- flights ----------
def raw_bts_rows():
    row = {
        "FlightDate": "2025-01-15", "Reporting_Airline": "UA",
        "Flight_Number_Reporting_Airline": 123, "Origin": "DEN", "Dest": "ORD",
        "CRSDepTime": "1435", "DepDelay": 22.0, "ArrDelay": 18.0, "Cancelled": 0.0,
        "Diverted": 0.0, "Distance": 888.0, "WeatherDelay": 10.0,
    }
    duplicate = dict(row)
    other_airport = dict(row, Origin="SEA", Flight_Number_Reporting_Airline=999)
    return pd.DataFrame([row, duplicate, other_airport])


def test_clean_flights_dedupes_filters_and_converts_to_utc():
    df = clean_flights(raw_bts_rows())
    assert len(df) == 1                       # duplicate removed, SEA filtered out
    assert df.loc[0, "cancelled"] == False    # noqa: E712  (1.00/0.00 -> bool)
    assert df.loc[0, "sched_dep_utc"] == pd.Timestamp("2025-01-15 21:35", tz="UTC")
    assert df.loc[0, "weather_hour_utc"] == pd.Timestamp("2025-01-15 21:00", tz="UTC")


# ---------- join ----------
def test_join_matches_the_departure_hour_without_duplicating_flights():
    flights = clean_flights(raw_bts_rows())
    weather = flatten_weather(sample_weather_json(), "DEN")
    joined = join_flights_weather(flights, weather)
    assert len(joined) == len(flights)
    assert joined.loc[0, "weather_category"] == "Snow"   # 21:00 UTC hour, not 22:00


# ---------- quality checks ----------
def test_quality_check_raises_on_low_match_rate():
    with pytest.raises(quality.DataQualityError):
        quality.check_min_rate(matched=80, total=100, minimum=0.95, name="test")
