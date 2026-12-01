"""Prepare the calendar context used in the rain-inclusive logistic trials."""

import argparse
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

from 高客流预警 import HIGH_TRAFFIC_PERCENTILE, ROOT
from 逻辑回归公共模块 import fit_and_predict
from 预警评价 import run_scheme_for_percentile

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


def predict_optimized(fitting, validation, *, holiday_timing=False, group_lag_7=False,
                      weekday_interaction=True):
    extra_columns = ()
    if holiday_timing:
        calendar = holiday_calendar()
        fitting = add_holiday_timing(fitting, calendar)
        validation = add_holiday_timing(validation, calendar)
        extra_columns = HOLIDAY_COLUMNS
    return fit_and_predict(fitting, validation, rain=True, weekday_interaction=weekday_interaction,
                           extra_columns=extra_columns, group_lag_7=group_lag_7)


def optimization_scheme_name(scheme, weekday_interaction):
    return scheme if weekday_interaction else f"{scheme}（无星期交互）"


def run_optimized_scheme(predict, scheme):
    parser = argparse.ArgumentParser(description=f"在验证期评估{scheme}的降雨逻辑回归")
    parser.add_argument("--percentile", type=int, choices=(HIGH_TRAFFIC_PERCENTILE,),
                        default=HIGH_TRAFFIC_PERCENTILE)
    parser.add_argument("--output-dir", type=Path, help="保存逐日预测和分组指标的目录")
    parser.add_argument("--without-weekday-interaction", action="store_true",
                        help="保留星期几和口岸方向主效应，取消两者的交互")
    args = parser.parse_args()
    weekday_interaction = not args.without_weekday_interaction
    method = partial(predict, weekday_interaction=weekday_interaction)
    name = optimization_scheme_name(scheme, weekday_interaction)
    run_scheme_for_percentile(method, name, args.percentile, args.output_dir)
