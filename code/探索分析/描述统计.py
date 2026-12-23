"""全期未筛选的客流规模与日期分组描述。"""

import pandas as pd

from 公共模块.文件读写 import EDA, TRAFFIC_PATH, save
from 公共模块.项目配置 import CALENDAR_FLAGS, DIRECTIONS, END, GROUP_FIELDS, KEY, POINTS, START
from 数据准备.clean_passenger import FIELDS as PASSENGER_FIELDS
from 数据准备.merge_traffic_calendar import BASE_FIELDS, FULL_FIELDS, read_csv, read_full_traffic

COUNTS = PASSENGER_FIELDS[3:]


def read_traffic(payload):
    """Check one record per date, port and direction and one calendar per date."""
    rows = read_csv(payload, FULL_FIELDS, TRAFFIC_PATH.name, legacy_fields=BASE_FIELDS)
    traffic = pd.DataFrame(rows, columns=BASE_FIELDS)
    traffic["date"] = pd.to_datetime(traffic["date"], format="%Y-%m-%d")
    numeric_columns = COUNTS + CALENDAR_FLAGS
    traffic[numeric_columns] = traffic[numeric_columns].astype("int64")
    traffic = traffic.sort_values(KEY, ignore_index=True)

    dates = pd.date_range(START, END, freq="D")
    expected = pd.MultiIndex.from_product([dates, POINTS, DIRECTIONS.values()], names=KEY)
    if not pd.MultiIndex.from_frame(traffic[KEY]).equals(expected):
        raise ValueError("Expected one record for each project date, port and direction.")
    counts = traffic[COUNTS]
    if (counts < 0).any().any() or not counts[COUNTS[:-1]].sum(axis=1).eq(counts["passengers"]).all():
        raise ValueError("Passenger counts must be nonnegative and add up to the reported total.")

    daily = traffic[["date", *CALENDAR_FLAGS]].drop_duplicates().set_index("date")
    if not daily.index.is_unique or not daily.isin([0, 1]).all().all():
        raise ValueError("Each date must have one set of binary calendar flags.")
    if not daily["is_weekend"].eq(daily.index.dayofweek >= 5).all():
        raise ValueError("Weekend flags must follow the Saturday/Sunday calendar.")
    if (daily["mainland_holiday"] & daily["mainland_makeup_workday"]).any():
        raise ValueError("Mainland holiday and makeup workday cannot share a date.")
    return traffic, daily


def describe(traffic):
    return traffic.groupby(GROUP_FIELDS).agg(
        days=("date", "size"),
        first_date=("date", "min"),
        last_date=("date", "max"),
        mean_passengers=("passengers", "mean"),
        sd_passengers=("passengers", "std"),
        min_passengers=("passengers", "min"),
        q1_passengers=("passengers", lambda values: values.quantile(.25)),
        median_passengers=("passengers", "median"),
        q3_passengers=("passengers", lambda values: values.quantile(.75)),
        max_passengers=("passengers", "max"),
    )


def calendar_views(daily):
    hk, mainland, makeup, weekend = (daily[column].eq(1) for column in CALENDAR_FLAGS)
    ordinary = ~(hk | mainland | makeup)
    return {
        "weekday": ~weekend,
        "weekend": weekend,
        "ordinary_weekday": ~weekend & ordinary,
        "ordinary_weekend": weekend & ordinary,
        "hk_holiday": hk,
        "mainland_holiday": mainland,
        "mainland_makeup_workday": makeup,
        "hk_holiday_only": hk & ~(mainland | makeup),
        "mainland_holiday_only": mainland & ~hk,
        "both_holidays": hk & mainland,
    }


def compare_calendar(traffic, views):
    summaries = pd.concat(
        {name: describe(traffic[traffic["date"].isin(mask.index[mask])]) for name, mask in views.items()},
        names=["calendar_group"],
    )
    baseline = summaries.loc["ordinary_weekday", "median_passengers"]
    change = (summaries["median_passengers"].div(baseline) - 1) * 100
    return summaries.assign(median_change_vs_ordinary_weekday_pct=change).reset_index()



def main():
    traffic, daily = read_traffic(read_full_traffic())
    save(EDA, "分方向描述统计.csv", describe(traffic).reset_index())
    save(EDA, "日期类别客流统计.csv", compare_calendar(traffic, calendar_views(daily)))
