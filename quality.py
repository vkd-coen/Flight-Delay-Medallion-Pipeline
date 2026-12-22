"""Data quality checks run between layers. Each check raises if the data is bad,
so bad data stops the pipeline instead of silently reaching Gold."""
import logging

log = logging.getLogger("quality")


class DataQualityError(Exception):
    """Raised when a data quality check fails."""


def check_not_empty(df, name):
    if df.empty:
        raise DataQualityError(f"{name}: no rows")
    log.info("[OK] %s: %d rows", name, len(df))


def check_no_nulls(df, columns, name):
    nulls = {c: int(df[c].isna().sum()) for c in columns if df[c].isna().any()}
    if nulls:
        raise DataQualityError(f"{name}: null values found {nulls}")
    log.info("[OK] %s: no nulls in %s", name, columns)


def check_unique(df, columns, name):
    dupes = int(df.duplicated(subset=columns).sum())
    if dupes:
        raise DataQualityError(f"{name}: {dupes} duplicate rows on {columns}")
    log.info("[OK] %s: unique on %s", name, columns)


def check_min_rate(matched, total, minimum, name):
    """E.g. at least 95% of flights must have matching weather."""
    rate = matched / total if total else 0
    if rate < minimum:
        raise DataQualityError(f"{name}: rate {rate:.1%} is below {minimum:.0%}")
    log.info("[OK] %s: %.1f%%", name, rate * 100)
