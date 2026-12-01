"""Compare the four alert schemes using the P80 high-traffic definition."""

import argparse
import json
import sys
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

import pandas as pd

import 假期前后方向降雨逻辑回归
import 星期交互降雨逻辑回归
import 朴素贝叶斯分类
import 降雨预报逻辑回归
from 高客流预警 import HIGH_TRAFFIC_PERCENTILE, OUTPUT_DIR, prepare_alert_samples, source_hashes
from 预警优化公共模块 import CALENDAR_PATH
from 预警评价 import (
    grouped_metrics,
    metric_row,
    prediction_table,
    print_threshold,
    run_validation,
    write_outputs,
)

SCHEMES = (
    朴素贝叶斯分类,
    降雨预报逻辑回归,
    星期交互降雨逻辑回归,
    假期前后方向降雨逻辑回归,
)
OPTIMIZED = "各自选定门槛"
COMMON_LIMIT = "相同提醒上限"
FIXED_THRESHOLD = 0.5
VALIDATION_ALERT_LIMIT = 540


def threshold_at_limit(run, limit):
    return max((choice for choice in run.candidates if choice.alerts <= limit),
               key=lambda choice: choice.alerts)


def compare_schemes(output_dir):
    hashes = source_hashes()
    calendar_hash = sha256(CALENDAR_PATH.read_bytes()).hexdigest()
    training, fitting, validation, thresholds = prepare_alert_samples()
    runs = {
        scheme.SCHEME: run_validation(
            scheme.predict, scheme.SCHEME, HIGH_TRAFFIC_PERCENTILE, training, fitting, validation,
        )
        for scheme in SCHEMES
    }

    model_parameters = {}
    overall = []
    by_group = []
    daily = []
    for run in runs.values():
        common_threshold = threshold_at_limit(run, VALIDATION_ALERT_LIMIT).probability
        model_parameters[run.scheme] = {
            "alert_threshold": run.threshold.probability,
            "shared_limit_alert_threshold": common_threshold,
            "parameters": run.parameters,
        }
        print_threshold(run)
        for stage, threshold in (
            ("概率门槛零点五", FIXED_THRESHOLD),
            (OPTIMIZED, run.threshold.probability),
            (COMMON_LIMIT, common_threshold),
        ):
            overall.append(metric_row(validation, run, threshold, stage=stage))
        by_group.extend(grouped_metrics(validation, run, run.threshold.probability, stage=OPTIMIZED))
        by_group.extend(grouped_metrics(validation, run, common_threshold, stage=COMMON_LIMIT))
        daily.append(prediction_table(validation, run, common_threshold))

    winner = max(runs.values(), key=lambda run: run.threshold.rank)
    final = runs[假期前后方向降雨逻辑回归.SCHEME]
    final_threshold = threshold_at_limit(final, VALIDATION_ALERT_LIMIT)
    parameters = {
        "input_sha256": hashes,
        "holiday_calendar_sha256": calendar_hash,
        "environment": {
            "python": sys.version.split()[0],
            **{package: version(package) for package in ("numpy", "pandas", "scipy", "scikit-learn")},
        },
        "training_end": training["date"].max().date().isoformat(),
        "validation_start": validation["date"].min().date().isoformat(),
        "validation_end": validation["date"].max().date().isoformat(),
        "definitions": {
            str(HIGH_TRAFFIC_PERCENTILE): {
                "passenger_thresholds": thresholds.to_dict(orient="records"),
                "validation_winner": winner.scheme,
                "models": model_parameters,
            },
        },
        "validation_alert_limit": VALIDATION_ALERT_LIMIT,
        "selected": {
            "percentile": HIGH_TRAFFIC_PERCENTILE,
            "scheme": final.scheme,
            "alert_threshold": final_threshold.probability,
        },
    }
    if source_hashes() != hashes or sha256(CALENDAR_PATH.read_bytes()).hexdigest() != calendar_hash:
        raise ValueError("The input tables changed during validation.")
    write_outputs(output_dir, {
        "验证期方案对照.csv": pd.DataFrame(overall),
        "验证期分组指标.csv": pd.DataFrame(by_group),
        "验证期逐日预警.csv": pd.concat(daily, ignore_index=True),
        "选定方案逐日预警.csv": prediction_table(
            validation, final, final_threshold.probability,
        ),
        "预警模型参数.json": json.dumps(parameters, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
    })
    print(f"选定 P{HIGH_TRAFFIC_PERCENTILE} {final.scheme}，提醒 {final_threshold.alerts} 条，"
          f"报对 {final_threshold.tp} 条，漏报 {final_threshold.fn} 条，误报 {final_threshold.fp} 条")
    print(f"结果已写入 {output_dir}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    compare_schemes(args.output_dir)


if __name__ == "__main__":
    main()
