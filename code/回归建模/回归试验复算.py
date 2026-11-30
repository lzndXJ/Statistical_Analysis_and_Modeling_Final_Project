"""Rebuild the combined validation tables for the three Issue #12 runs."""

import argparse
from functools import partial
from pathlib import Path

import numpy as np

import 降雨预报回归
import 星期交互降雨回归
from 回归公共模块 import (
    OUTPUT_DIR,
    WEEKDAY_TRIAL_DIR,
    WEEKEND_LAG_TRIAL_DIR,
    fit_and_predict_regressions,
    ordinary_day_mask,
    prepare_train_validation,
    score_predictions,
    write_results,
)


def design_matrix(data, *, weekday_interaction=False, weekend_lag_interaction=False):
    if weekend_lag_interaction:
        ordinary_weekend = data["is_weekend"].eq(1) & ordinary_day_mask(data)
        weekday_design = 星期交互降雨回归.design_matrix(data)
        return np.column_stack([weekday_design, data["lag_7"] * ordinary_weekend])
    if weekday_interaction:
        return 星期交互降雨回归.design_matrix(data)
    return 降雨预报回归.design_matrix(data)


def fit_and_predict(
    training, validation, *, weekday_interaction=False, weekend_lag_interaction=False,
):
    matrix = partial(
        design_matrix,
        weekday_interaction=weekday_interaction,
        weekend_lag_interaction=weekend_lag_interaction,
    )
    return fit_and_predict_regressions(training, validation, matrix)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weekday-interaction", action="store_true",
                        help="Allow weekday effects to vary by port and direction.")
    parser.add_argument("--weekend-lag-interaction", action="store_true",
                        help="Extend the weekday trial with a separate lag-7 slope on ordinary weekends.")
    parser.add_argument("--output-dir", type=Path,
                        help="Destination for the two validation CSVs.")
    args = parser.parse_args()

    training, validation = prepare_train_validation()
    predictions, training_days, training_rows = fit_and_predict(
        training, validation, weekday_interaction=args.weekday_interaction,
        weekend_lag_interaction=args.weekend_lag_interaction,
    )
    metrics = score_predictions(training, validation, predictions)
    output = args.output_dir
    if output is None:
        if args.weekend_lag_interaction:
            output = WEEKEND_LAG_TRIAL_DIR
        elif args.weekday_interaction:
            output = WEEKDAY_TRIAL_DIR
        else:
            output = OUTPUT_DIR
    write_results(output, predictions, metrics)

    overall = metrics.loc[metrics["scope"].eq("overall"), ["model", "mae", "rmse"]]
    best = overall.sort_values(["mae", "rmse"]).iloc[0]["model"]
    print(f"Shared fit: {training_days} days / {training_rows} rows")
    print(f"Validation: {validation['date'].nunique()} days / {len(validation)} rows")
    print(overall.to_string(index=False, float_format="{:.2f}".format))
    print(f"Selected by validation MAE: {best}")


if __name__ == "__main__":
    main()
