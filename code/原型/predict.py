"""Run the two frozen models on input data supplied for a target day."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

for directory in ("最终评估", "预警建模", "回归建模"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / directory))

import 分类四方案最终对照 as classification
from 分类改进模型 import HISTORY_SETS, prepare_panel
from 回归公共模块 import GROUPS, HIGH_PSR, HOLIDAY_FLAGS, TRAIN_END, TEST_START, prepare_data
from 星期交互降雨回归 import predict as predict_regression
from 预警评价 import alert_flags

RAIN_LEVELS = ("Low", "Medium Low", "Medium", "Medium High", "High")
GROUP_KEYS = {f"{point}|{direction}": (point, direction) for point, direction in GROUPS}
DATE_FLAGS = (*HOLIDAY_FLAGS, "previousHoliday", "nextHoliday")


class InputError(ValueError):
    pass


def parse_inputs(payload):
    if not isinstance(payload, dict):
        raise InputError("请提供预测输入。")
    try:
        target = date.fromisoformat(payload["date"])
        if target.isoformat() != payload["date"] or target < TEST_START.date():
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise InputError("目标日须为 2026-06-01 或之后的有效日期。")
    flags = payload.get("flags")
    if not isinstance(flags, dict) or any(
        type(flags.get(flag)) is not int or flags[flag] not in (0, 1) for flag in DATE_FLAGS
    ):
        raise InputError("请填写目标日及相邻日假期信息。")
    rain = payload.get("rain")
    if "rain" not in payload or (rain is not None and rain not in RAIN_LEVELS):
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
            raise InputError("D−2 至 D−8 的客流均须为非负整数，且不得留空。")
        rows.append({
            "date": pd.Timestamp(target), "control_point": point, "direction": direction,
            **{flag: flags[flag] for flag in HOLIDAY_FLAGS},
            "is_weekend": int(target.weekday() >= 5), "weekday": target.weekday() + 1,
            "rain_high": float(rain in HIGH_PSR) if rain is not None else np.nan,
            "lag_2": values[0], "lag_7": values[5], "mean_d2_d8": sum(values) / 7,
            # The existing regression helper returns this column for evaluation.
            # A prediction request supplies no target-day actual count.
            "passengers": np.nan,
        })
    return pd.DataFrame(rows), target, flags


class PredictionModel:
    def __init__(self):
        original, self.references, _, frozen = classification.load_selection(classification.OUTPUT)
        self.selected = frozen["model"]
        self.thresholds = pd.DataFrame(original["passenger_thresholds"])
        self.training = prepare_data(end_date=TRAIN_END)
        history_names = {"relative_lag_2", "relative_lag_7", "relative_recent"}
        for spec in (self.selected["spec"], self.references["改进贝叶斯"]["spec"]):
            if set(HISTORY_SETS[spec["history"]]) != history_names:
                raise RuntimeError("定版模型历史特征已变化，须更新原型输入接口。")

    def predict(self, payload):
        rows, target, flags = parse_inputs(payload)
        rows = rows.merge(self.thresholds[["control_point", "direction", "min_high_passengers"]],
                          on=["control_point", "direction"], validate="one_to_one")
        cutoff = rows["min_high_passengers"].to_numpy(dtype=float)
        holiday = bool(flags["hk_holiday"] or flags["mainland_holiday"])
        calendar = pd.DataFrame({
            "hk_holiday": [flags["hk_holiday"]],
            "mainland_holiday": [flags["mainland_holiday"]],
            "holiday_eve": [not holiday and bool(flags["nextHoliday"])],
            "holiday_return_day": [not holiday and bool(flags["previousHoliday"])],
        }, index=pd.DatetimeIndex([pd.Timestamp(target)], name="date"))
        history = {
            "relative_lag_2": rows["lag_2"].to_numpy() / cutoff,
            "relative_lag_7": rows["lag_7"].to_numpy() / cutoff,
            "relative_recent": rows["mean_d2_d8"].to_numpy() / cutoff,
        }
        with threadpool_limits(limits=1):
            regression = predict_regression(self.training, rows)["pred_linear_rain"].to_numpy()
            panel = prepare_panel(rows, history=history, calendar=calendar)
            spec, fit = self.selected["spec"], self.selected["fit"]
            levels, present = classification.forecast_levels(panel, fit, spec)
            risk = classification.risk_from_errors(panel, fit, spec, levels, present)
            bayes = classification.original_bayes_scores(panel, self.references)
            probabilities = classification.mixed_probability(panel, risk, bayes, spec)
            threshold = self.selected["alert_threshold"]
            alerts = alert_flags(probabilities, threshold)
        if not (np.isfinite(regression).all() and np.isfinite(probabilities).all()
                and ((probabilities >= 0) & (probabilities <= 1)).all()):
            raise RuntimeError("模型未生成有效预测。")
        results = []
        for index, (point, direction) in enumerate(rows[["control_point", "direction"]].itertuples(index=False, name=None)):
            results.append({
                "group": f"{point}|{direction}", "predicted": float(regression[index]),
                "probability": float(probabilities[index]), "highLine": int(cutoff[index]),
                "alert": bool(alerts[index]),
            })
        return {
            "date": target.isoformat(), "cutoff": f"{target - timedelta(days=1)} 18:00 HKT",
            "threshold": threshold, "rows": results,
            "regressionModel": "星期交互降雨回归", "classificationModel": "误差分布贝叶斯",
        }


def main():
    try:
        payload = json.load(sys.stdin)
        # Validate before loading the model dependencies and fitted parameters.
        parse_inputs(payload)
        result = PredictionModel().predict(payload)
    except (InputError, json.JSONDecodeError) as error:
        result = {"error": str(error)}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
