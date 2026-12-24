"""从归档参数推理一天的六个方向。--batch 供联调时复用同一组参数。"""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import configure_paths

configure_paths()

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import 星期交互降雨回归 as regression
import 误差分布概率模型 as classification
from 公共模块.文件读写 import CLS_MODELS, load, source_hashes
from 公共模块.数据与特征 import read_holiday_calendar
from 公共模块.项目配置 import (
    FORECAST_CUTOFF, GROUPS, HIGH_PSR, HOLIDAY_FIELDS, HOLIDAY_FLAGS, PSR_LEVELS, TEST_START,
)
from 回归模型对照 import load_parameters

GROUP_KEYS = {f"{point}|{direction}": (point, direction) for point, direction in GROUPS}
DATE_FLAGS = (*HOLIDAY_FLAGS, "previousHoliday", "nextHoliday")


class InputError(ValueError):
    pass


def parse_inputs(payload):
    if not isinstance(payload, dict):
        raise InputError("请提供预测输入。")
    try:
        target = date.fromisoformat(payload["date"])
        if target.isoformat() != payload["date"] or target < TEST_START:
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise InputError(f"目标日须为 {TEST_START} 或之后的有效日期。") from None
    flags = payload.get("flags")
    if not isinstance(flags, dict) or any(
        type(flags.get(flag)) is not int or flags[flag] not in (0, 1) for flag in DATE_FLAGS
    ):
        raise InputError("请填写目标日及相邻日假期信息。")
    if flags["mainland_holiday"] == flags["mainland_makeup_workday"] == 1:
        raise InputError("内地假期和内地补班不能同时为“是”，请将其中一项改为“否”。")
    rain = payload.get("rain")
    if "rain" not in payload or (rain is not None and rain not in PSR_LEVELS):
        raise InputError("请选择有效的次日显著降雨预报，或选择无预报。")
    counts = payload.get("history")
    if not isinstance(counts, dict) or set(counts) != set(GROUP_KEYS):
        raise InputError("请提供全部六个方向的历史客流。")
    rows = []
    for key, (point, direction) in GROUP_KEYS.items():
        values = counts[key]
        if not isinstance(values, list) or len(values) != 7 or any(
            type(value) is not int or not 0 <= value <= 2**53 - 1 for value in values
        ):
            raise InputError(f"{key} 的 D−2 至 D−8 客流均须为非负整数，且不得留空。")
        rows.append({
            "date": pd.Timestamp(target), "control_point": point, "direction": direction,
            **{flag: flags[flag] for flag in HOLIDAY_FLAGS},
            "is_weekend": int(target.weekday() >= 5), "weekday": target.isoweekday(),
            "rain_high": float(rain in HIGH_PSR) if rain is not None else np.nan,
            "lag_2": values[0], "lag_7": values[5], "mean_d2_d8": sum(values) / 7,
        })
    return pd.DataFrame(rows), target, flags


def archived_flags():
    calendar = read_holiday_calendar()
    holiday = calendar[HOLIDAY_FIELDS].eq(1).any(axis=1)
    calendar["previousHoliday"] = holiday.shift(1)
    calendar["nextHoliday"] = holiday.shift(-1)
    return {day.date(): fields for day, fields in calendar.iloc[1:-1].to_dict("index").items()}


def scenario_calendar(target, flags):
    # 分类模型仅判断目标日是否放假。是否为普通工作日由回归模型另外判断。
    nonholiday = not any(flags[key] for key in HOLIDAY_FIELDS)
    return pd.DataFrame({
        **{key: [flags[key]] for key in HOLIDAY_FIELDS},
        "holiday_eve": [nonholiday and bool(flags["nextHoliday"])],
        "holiday_return_day": [nonholiday and bool(flags["previousHoliday"])],
    }, index=pd.Index([pd.Timestamp(target)], name="date"))


class PredictionModel:
    def __init__(self):
        hashes = source_hashes()
        self.regression = load_parameters(regression, hashes)
        model = load(CLS_MODELS, classification.SCHEME + ".json")
        if model["scheme"] != classification.SCHEME or model["input_sha256"] != hashes:
            raise ValueError("分类模型与方案名称或输入数据版本不一致。")
        self.classification = model["parameters"]
        self.threshold = model["alert_threshold"]
        self.limits = {(r["control_point"], r["direction"]): r["min_high_passengers"]
                       for r in model["passenger_thresholds"]}
        if len(model["passenger_thresholds"]) != len(GROUPS) or set(self.limits) != set(GROUPS):
            raise ValueError("分类模型必须提供六个方向各自的 P80 人数线。")
        self.calendar = archived_flags()

    def predict(self, payload):
        rows, target, flags = parse_inputs(payload)
        rows["min_high_passengers"] = [self.limits[group] for group in GROUPS]
        archived = self.calendar.get(target)
        reg_args, cls_args = {}, {}
        if archived is None or any(flags[key] != value for key, value in archived.items()):
            reg_args["next_holiday"] = bool(flags["nextHoliday"])
            cls_args["calendar"] = scenario_calendar(target, flags)
        # 两个模型独立推理，回归函数内部已经应用节前修正。
        predicted = regression.predict_from_parameters(rows, self.regression, **reg_args)
        probabilities = classification.predict_from_parameters(rows, self.classification, **cls_args)
        if not (np.isfinite(predicted).all() and ((probabilities >= 0) & (probabilities <= 1)).all()):
            raise ValueError("模型未生成有效预测。")
        results = []
        for key, count, prob in zip(GROUP_KEYS, predicted, probabilities, strict=True):
            results.append({
                "group": key, "predicted": float(count), "highLine": self.limits[GROUP_KEYS[key]],
                "probability": float(prob), "alert": bool(prob >= self.threshold),
            })
        return {
            "date": target.isoformat(),
            "cutoff": f"{target - timedelta(days=1)} {FORECAST_CUTOFF:%H:%M} HKT",
            "threshold": self.threshold, "rows": results,
            "regressionModel": regression.SCHEME, "classificationModel": classification.SCHEME,
        }


def main():
    try:
        payload = json.load(sys.stdin)
        model = PredictionModel()
        with threadpool_limits(limits=1):
            if sys.argv[1:] == ["--batch"]:
                result = [model.predict(item) for item in payload]
            else:
                result = model.predict(payload)
    except (InputError, json.JSONDecodeError) as error:
        result = {"error": str(error)}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
