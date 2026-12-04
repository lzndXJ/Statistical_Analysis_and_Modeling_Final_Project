"""Prepare adjacent-holiday features for the traffic alert models."""

import numpy as np
import pandas as pd

from 高客流预警 import ROOT

CALENDAR_PATH = ROOT / "data" / "holidays.csv"
HOLIDAY_FIELDS = ["hk_holiday", "mainland_holiday"]
HOLIDAY_TIMING = ("holiday_eve", "holiday_return_day")
HOLIDAY_COLUMNS = (*HOLIDAY_TIMING, "holiday_eve_departure", "holiday_return_departure")


def holiday_calendar():
    calendar = pd.read_csv(CALENDAR_PATH, usecols=["date", *HOLIDAY_FIELDS],
                           parse_dates=["date"]).set_index("date").sort_index()
    if (calendar.empty or not calendar.index.is_unique
            or not calendar.index.to_series().diff().dropna().eq(pd.Timedelta(days=1)).all()):
        raise ValueError("The holiday calendar must cover consecutive, unique dates.")
    holiday = calendar[HOLIDAY_FIELDS].eq(1).any(axis=1)
    calendar["holiday_eve"] = ~holiday & holiday.shift(-1, fill_value=False)
    calendar["holiday_return_day"] = ~holiday & holiday.shift(1, fill_value=False)
    # The first and last days lack one of the adjacent dates needed for this comparison.
    return calendar.iloc[1:-1]


def add_holiday_timing(rows, calendar):
    matched = calendar.reindex(rows["date"])
    if matched.isna().to_numpy().any():
        raise ValueError("The calendar must include each target date and its adjacent days.")
    if not np.array_equal(matched[HOLIDAY_FIELDS].to_numpy(), rows[HOLIDAY_FIELDS].to_numpy()):
        raise ValueError("The holiday calendar and analysis table have different holiday flags.")
    timing = matched[list(HOLIDAY_TIMING)].to_numpy(dtype=bool)
    departure = rows["direction"].eq("departure").to_numpy()
    extra = np.column_stack([timing, timing & departure[:, None]])
    return rows.assign(**dict(zip(HOLIDAY_COLUMNS, extra.T)))
