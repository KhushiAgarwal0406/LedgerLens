"""Time helpers."""

from __future__ import annotations

import pandas as pd

_EPOCH = pd.Timestamp(0, tz="UTC")


def to_epoch_seconds(values) -> pd.Series:
    """POSIX seconds for datetime-like values, independent of pandas' storage unit.

    pandas 3 may store datetimes as s/ms/us instead of ns, so the common
    ``astype("int64") // 10**9`` idiom gives the wrong answer. Subtracting the
    epoch and dividing by one second is always correct.
    """
    s = pd.to_datetime(pd.Series(values), utc=True, format="ISO8601") if not isinstance(values, pd.Series) \
        else pd.to_datetime(values, utc=True, format="ISO8601")
    return (s - _EPOCH) // pd.Timedelta(seconds=1)
