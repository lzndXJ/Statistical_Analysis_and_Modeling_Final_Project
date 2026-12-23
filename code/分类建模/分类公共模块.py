"""节假日相邻日期、相对客流与训练权重。"""

import numpy as np
import pandas as pd

from 公共模块.文件读写 import CALENDAR_PATH, HISTORY_PATH
from 公共模块.数据与特征 import read_counts, read_holiday_calendar
from 公共模块.项目配置 import GROUPS, GROUP_CODES, GROUP_FIELDS, HOLIDAY_FIELDS, HOLIDAY_FLAGS

HOLIDAY_TIMING = ("holiday_eve", "holiday_return_day")
HOLIDAY_COLUMNS = (*HOLIDAY_TIMING, "holiday_eve_departure", "holiday_return_departure")


def holiday_calendar():
    calendar = read_holiday_calendar()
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


HISTORY_SETS = {
    "三项相对客流": ("relative_lag_2", "relative_lag_7", "relative_recent"),
    "同星期历史": ("relative_lag_2", "relative_lag_7", "relative_recent", "same_weekday", "weekly_change"),
    "同类日期历史": ("relative_lag_2", "relative_lag_7", "relative_recent", "same_weekday", "same_day_type",
                  "matching_weekday"),
    "同类历史及变化": ("relative_lag_2", "relative_lag_7", "relative_recent", "same_weekday", "same_day_type",
                   "matching_weekday", "weekly_change", "recent_change", "same_type_high_share"),
}
BANDS = (0.55, 0.70, 0.80, 0.90, 0.97, 1.02, 1.10, 1.25)


def day_type(flags, weekend):
    holiday = flags[:, :2].any(axis=1)
    makeup = flags[:, 2].astype(bool)
    return np.select([holiday, makeup, weekend], [2, 3, 1], default=0)


def history_features(rows):
    """Build each historical window by date and by port direction, with earlier-date fallbacks."""
    history = read_counts(HISTORY_PATH, end_date=rows["date"].max()).set_index(
        ["date", *GROUP_FIELDS]
    )["passengers"]
    calendar = pd.read_csv(CALENDAR_PATH, parse_dates=["date"]).set_index("date")
    lags = range(2, 30)
    keys = rows[GROUP_FIELDS]
    history_counts, past_types = [], []
    for lag in lags:
        dates = rows["date"] - pd.Timedelta(days=lag)
        index = pd.MultiIndex.from_arrays([dates, keys["control_point"], keys["direction"]])
        history_counts.append(history.reindex(index).to_numpy(dtype=float))
        past = calendar.reindex(dates)
        types = day_type(past[HOLIDAY_FLAGS].fillna(0).to_numpy(dtype=bool), past["is_weekend"].eq(1))
        past_types.append(types)

    cutoff = rows["min_high_passengers"].to_numpy(dtype=float)
    relative = np.column_stack(history_counts) / cutoff[:, None]
    steps = np.column_stack(past_types)
    types = day_type(rows[HOLIDAY_FLAGS].to_numpy(dtype=bool), rows["is_weekend"].eq(1))
    matching = (steps == types[:, None]) & np.isfinite(relative)
    same_week_indices = np.array([7, 14, 21, 28]) - 2
    same_week = relative[:, same_week_indices]
    week_weights = np.array([4.0, 3.0, 2.0, 1.0])
    same_weekday = masked_average(same_week, np.isfinite(same_week) * week_weights,
                                  rows["lag_7"].to_numpy() / cutoff)
    same_day_type = masked_average(relative, matching / np.sqrt(np.array(list(lags))), same_weekday)
    matching_weekday = masked_average(same_week, matching[:, same_week_indices] * week_weights,
                                      same_weekday)
    recent = rows["mean_d2_d8"].to_numpy() / cutoff
    preceding = masked_average(relative[:, 7:14], np.isfinite(relative[:, 7:14]), recent)
    past_week = masked_average(same_week[:, 1:], np.isfinite(same_week[:, 1:]), same_weekday)
    return {
        "relative_lag_2": rows["lag_2"].to_numpy() / cutoff,
        "relative_lag_7": rows["lag_7"].to_numpy() / cutoff,
        "relative_recent": recent,
        "same_weekday": same_weekday,
        "same_day_type": same_day_type,
        "matching_weekday": matching_weekday,
        "weekly_change": rows["lag_7"].to_numpy() / cutoff - past_week,
        "recent_change": recent - preceding,
        "same_type_high_share": masked_average(relative >= 1, matching, same_weekday >= 1),
    }


def masked_average(values, weights, fallback):
    totals = weights.sum(axis=1)
    numerator = (np.where(weights > 0, values, 0.0) * weights).sum(axis=1)
    return np.divide(numerator, totals, out=np.asarray(fallback, dtype=float).copy(), where=totals > 0)


def prepare_panel(rows, *, extended=False, calendar=None):
    # 配置筛选才需要长窗口。所选方案直接使用三个已核对的客流特征。
    cutoff = rows["min_high_passengers"].to_numpy()
    history = history_features(rows) if extended else {
        "relative_lag_2": rows.lag_2.to_numpy() / cutoff,
        "relative_lag_7": rows.lag_7.to_numpy() / cutoff,
        "relative_recent": rows.mean_d2_d8.to_numpy() / cutoff,
    }
    group = pd.MultiIndex.from_frame(rows[GROUP_FIELDS]).map(GROUP_CODES).to_numpy(dtype=int)
    weekday = rows["weekday"].to_numpy(dtype=int) - 1
    holiday = rows[HOLIDAY_FLAGS].to_numpy(dtype=int)
    kind = day_type(holiday, rows["is_weekend"].eq(1))
    rain = rows["rain_high"].to_numpy(dtype=float)
    if calendar is None:
        calendar = holiday_calendar()
    timing = add_holiday_timing(rows, calendar)[list(HOLIDAY_COLUMNS)].to_numpy(dtype=int)
    return {
        "group": group, "weekday": weekday, "kind": kind, "holiday": holiday,
        "timing": timing, "rain": rain, "history": history,
    }


def time_weights(rows, half_life):
    age = (rows["date"].max() - rows["date"]).dt.days.to_numpy()
    weights = np.exp2(-age / half_life) if half_life else np.ones(len(rows))
    return weights / weights.mean()

def demand_design(panel, spec):
    groups = [panel["group"] == i for i in range(1, len(GROUPS))]
    weekdays = [panel["weekday"] == i for i in range(1, 7)]
    names = HISTORY_SETS[spec["history"]]
    history = [panel["history"][name] for name in names]
    columns = [*groups, *weekdays, panel["holiday"], panel["timing"], *history]
    if spec["terms"] != "相加":
        columns.extend(group & weekday for group in groups for weekday in weekdays)
    if spec["terms"] == "日期类型与客流交互":
        kind = panel["kind"]
        volumes = [panel["history"][name] - 1 for name in names if name in
                   {"relative_lag_7", "relative_recent", "same_day_type", "matching_weekday"}]
        columns.extend(volume * (kind == day) for volume in volumes for day in (1, 2, 3))
        columns.extend(np.maximum(volume, 0) for volume in volumes)
    return np.column_stack(columns)
