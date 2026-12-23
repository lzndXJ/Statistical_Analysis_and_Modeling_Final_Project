"""按口岸方向和时间段计算客流相关系数。"""

import numpy as np
import pandas as pd

from 公共模块.文件读写 import EDA, save
from 公共模块.数据与特征 import (
    fitting_sample, label_samples, passenger_thresholds, prepare_train_validation,
)
from 公共模块.项目配置 import GROUP_FIELDS, HISTORY_FIELDS, HOLIDAY_FLAGS, PSR_CODES

DAY_TYPES = ("普通工作日", "普通周末", "两地任一放假", "内地补班")


def prepare_relationship_samples():
    """相关分析和图形使用共同的训练人数线。"""
    train, validation = prepare_train_validation()
    thresholds = passenger_thresholds(train)
    samples = {}
    for period, data in (("训练期", train), ("验证期", validation)):
        rows = label_samples(fitting_sample(data), thresholds)
        holiday = rows["hk_holiday"].eq(1) | rows["mainland_holiday"].eq(1)
        makeup = rows["mainland_makeup_workday"].eq(1)
        if (holiday & makeup).any():
            raise ValueError("Holiday and makeup classifications overlap.")
        rows["day_type"] = np.select(
            [holiday, makeup, rows["is_weekend"].eq(1)],
            [DAY_TYPES[2], DAY_TYPES[3], DAY_TYPES[1]],
            default=DAY_TYPES[0],
        )
        rows["lag7_high"] = rows["lag_7"].ge(rows["min_high_passengers"])
        rows["relative_passengers"] = rows["passengers"] / rows["min_high_passengers"]
        samples[period] = rows
    return samples


def weekday_deviations(group, fields):
    """For one direction and period, compare each column to its own weekday mean."""
    return group[fields] - group.groupby("weekday")[fields].transform("mean")


def main():
    results = []
    for period, rows in prepare_relationship_samples().items():
        for (port, direction), part in rows.groupby(GROUP_FIELDS):
            y = part.passengers
            raw = {key: part[key].corr(y) for key in [*HISTORY_FIELDS, *HOLIDAY_FLAGS, "rain_high"]}
            level = part.forecast_psr.map(PSR_CODES)
            dev = weekday_deviations(part, ["lag_7", "passengers"])
            results.append({
                "period": period, "control_point": port, "direction": direction, "n": len(part),
                **raw, "psr_spearman": level.corr(y, method="spearman"),
                "lag_7_weekday_adjusted": dev.lag_7.corr(dev.passengers),
            })
    save(EDA, "分方向相关系数.csv", pd.DataFrame(results))
