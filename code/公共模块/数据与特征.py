"""读取客流和日历、构建模型输入、按时间划分样本并计算训练期人数线。"""

import numpy as np
import pandas as pd

from .文件读写 import CALENDAR_PATH, HISTORY_PATH, TRAFFIC_PATH
from .项目配置 import (
    CALENDAR_FLAGS, DAY, DIRECTION_LEVELS, END, GROUP_FIELDS, GROUPS, HIGH_PSR,
    HIGH_PSR_SCOPE, HIGH_TRAFFIC_PERCENTILE, HISTORY_FIELDS, HOLIDAY_FIELDS, HOLIDAY_FLAGS, KEY, POINTS, PSR_LEVELS,
    QUANTILE_FIELD, START, TEST_START, TRAIN_END, VALIDATION_END, VALIDATION_START,
)


def read_counts(path, fields=(), *, count_field="passengers", end_date=VALIDATION_END):
    data = pd.read_csv(
        path, usecols=[*KEY, count_field, *fields], encoding="utf-8-sig",
        keep_default_na=False, na_values=[""],
    )
    dates = pd.to_datetime(data["date"], format="%Y-%m-%d", errors="coerce")
    if dates.isna().any() or not dates.dt.strftime("%Y-%m-%d").eq(data["date"]).all():
        raise ValueError(f"Expected YYYY-MM-DD dates in {path.name}")
    data["date"] = dates
    if end_date is not None:
        data = data.loc[data["date"].le(pd.Timestamp(end_date))].copy()
    if (data.duplicated(KEY).any() or not data["control_point"].isin(POINTS).all()
            or not data["direction"].isin(DIRECTION_LEVELS).all()):
        raise ValueError(f"Invalid or duplicate date, port and direction keys in {path.name}")
    counts = pd.to_numeric(data[count_field], errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(counts).all() or (counts < 0).any() or (counts != np.floor(counts)).any():
        raise ValueError(f"Passenger counts must be nonnegative integers in {path.name}")
    data[count_field] = counts.astype("int64")
    return data


def read_analysis_table(*, end_date=VALIDATION_END):
    traffic = read_counts(TRAFFIC_PATH, [*CALENDAR_FLAGS, "forecast_psr"], end_date=end_date)
    if not traffic[CALENDAR_FLAGS].isin([0, 1]).to_numpy().all():
        raise ValueError("Calendar flags must be 0 or 1.")
    forecast = traffic["forecast_psr"].dropna()
    if not forecast.isin(PSR_LEVELS).all():
        raise ValueError("Unknown rainfall probability level.")
    return traffic.sort_values(KEY, ignore_index=True)


def prepare_data(*, end_date=VALIDATION_END):
    traffic = read_analysis_table(end_date=end_date)
    history = read_counts(HISTORY_PATH, end_date=end_date).set_index(KEY)["passengers"]
    actual = history.reindex(pd.MultiIndex.from_frame(traffic[KEY])).to_numpy()
    if not np.array_equal(actual, traffic["passengers"].to_numpy()):
        raise ValueError("Analysis-table passenger counts differ from the cleaned source.")

    # 从完整客流表按日期和方向取值，筛除台风日后历史窗口仍按自然日对齐。
    recent = {}
    for lag in range(2, 9):
        keys = pd.MultiIndex.from_arrays([
            traffic["date"] - pd.Timedelta(days=lag),
            traffic["control_point"],
            traffic["direction"],
        ])
        recent[lag] = history.reindex(keys).to_numpy()
    traffic["lag_2"] = recent[2]
    traffic["lag_7"] = recent[7]
    traffic["mean_d2_d8"] = np.column_stack(list(recent.values())).mean(axis=1)
    traffic["weekday"] = traffic["date"].dt.dayofweek + 1
    forecast = traffic["forecast_psr"]
    traffic["rain_high"] = forecast.isin(HIGH_PSR).astype(float).where(forecast.notna())
    return traffic


def ordinary_day_mask(data):
    return data[HOLIDAY_FLAGS].sum(axis=1).eq(0)


def read_holiday_calendar():
    """保留首尾日期，以便查询节前及节后日期。"""
    calendar = pd.read_csv(CALENDAR_PATH, usecols=["date", *HOLIDAY_FIELDS],
                           parse_dates=["date"]).set_index("date").sort_index()
    if (calendar.empty or not calendar.index.is_unique
            or not calendar.index.to_series().diff().dropna().eq(pd.Timedelta(days=1)).all()):
        raise ValueError("假期日历须按自然日连续且无重复")
    return calendar


def scenario_masks(rows):
    """回归和分类评估共用的日期、天气分组，分组之间允许重叠。"""
    weekend = rows.is_weekend.eq(1)
    ordinary = ordinary_day_mask(rows)
    hk = rows.hk_holiday.eq(1)
    mainland = rows.mainland_holiday.eq(1)
    return {
        "weekend": weekend,
        "ordinary_weekday": ordinary & ~weekend,
        "ordinary_weekend": ordinary & weekend,
        "hk_holiday": hk,
        "mainland_holiday": mainland,
        "both_holidays": hk & mainland,
        "mainland_makeup_workday": rows.mainland_makeup_workday.eq(1),
        HIGH_PSR_SCOPE: rows.forecast_psr.isin(HIGH_PSR),
        "either_holiday": hk | mainland,
    }


def additive_design_columns(data, *, include_holidays=True):
    # Treatment coding uses Lo Wu arrival and Monday as the reference levels.
    group_indicators = [
        data["control_point"].eq(point) & data["direction"].eq(direction)
        for point, direction in GROUPS[1:]
    ]
    weekday_indicators = [data["weekday"].eq(day) for day in range(2, 8)]
    numeric_fields = [*HOLIDAY_FLAGS, *HISTORY_FIELDS] if include_holidays else HISTORY_FIELDS
    numeric = data[numeric_fields].to_numpy(dtype=float)
    columns = [np.ones(len(data)), *group_indicators, *weekday_indicators, numeric]
    return columns, group_indicators, weekday_indicators


def fitting_sample(rows):
    """各方案用相同的完整样本拟合，人数线另以全部保留的训练记录计算。"""
    return rows.dropna(subset=[*HISTORY_FIELDS, "rain_high"]).copy()


def passenger_thresholds(training):
    """按六个方向分别求分位数，线性插值后保留一位小数，再向上取整。"""
    levels = training.groupby(GROUP_FIELDS)["passengers"].quantile(HIGH_TRAFFIC_PERCENTILE / 100)
    bounds = levels.reindex(pd.MultiIndex.from_tuples(GROUPS, names=GROUP_FIELDS))
    if bounds.isna().any():
        raise ValueError("各口岸方向均需有训练记录才能计算人数线")
    table = bounds.round(1).rename(QUANTILE_FIELD).reset_index()
    table["min_high_passengers"] = np.ceil(table[QUANTILE_FIELD]).astype("int64")
    return table


def label_samples(rows, thresholds):
    """仅按口岸方向匹配已确定的人数线，保留原行序和索引。"""
    # 同一批记录可用于不同模型的评价，已有标签时也按传入的人数线重算。
    limits = thresholds.set_index(GROUP_FIELDS, verify_integrity=True)["min_high_passengers"]
    keys = pd.MultiIndex.from_frame(rows[GROUP_FIELDS])
    labeled = rows.assign(min_high_passengers=limits.reindex(keys).to_numpy())
    if labeled.min_high_passengers.isna().any():
        raise ValueError("存在未匹配高客流人数线的口岸方向")
    labeled["actual_high"] = labeled.passengers.ge(labeled.min_high_passengers)
    return labeled


def inner_validation_mask(rows):
    """边界复核时从完整验证期的首尾各去掉一天。"""
    return rows.date.between(pd.Timestamp(VALIDATION_START + DAY), pd.Timestamp(VALIDATION_END - DAY))


def training_rows(traffic):
    return traffic.loc[traffic.date.between(pd.Timestamp(START), pd.Timestamp(TRAIN_END))]


def prepare_train_validation():
    traffic = prepare_data()
    training = training_rows(traffic)
    validation = traffic.loc[traffic["date"].ge(pd.Timestamp(VALIDATION_START))]
    if validation.empty:
        raise ValueError("The analysis table has no retained validation records.")
    return training, validation


def prepare_train_test():
    """Load the original training rows and the fixed, complete test panel."""
    traffic = prepare_data(end_date=END)
    training = training_rows(traffic)
    test = traffic.loc[traffic["date"].between(pd.Timestamp(TEST_START), pd.Timestamp(END))]
    expected = pd.MultiIndex.from_tuples(
        [(day, *group) for day in pd.date_range(TEST_START, END) for group in GROUPS],
        names=KEY,
    )
    observed = pd.MultiIndex.from_frame(test[KEY])
    if len(observed) != len(expected) or not expected.difference(observed).empty:
        raise ValueError("Test coverage must include all six port directions on every target date.")
    if test[HISTORY_FIELDS].isna().to_numpy().any():
        raise ValueError("Test rows require the complete D-8 through D-2 passenger history.")
    return training, test
