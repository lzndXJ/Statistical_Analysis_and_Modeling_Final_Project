"""Validate the selected rainfall regression with port-direction weekday interactions."""

import numpy as np

from 回归公共模块 import (
    additive_design_columns,
    fit_and_predict_regressions,
    run_single_model,
)


def design_matrix(data):
    columns, group_indicators, weekday_indicators = additive_design_columns(data)
    columns.extend(
        group & weekday
        for group in group_indicators
        for weekday in weekday_indicators
    )
    return np.column_stack(columns)


def predict(training, validation):
    predictions, _, _ = fit_and_predict_regressions(training, validation, design_matrix)
    return predictions


if __name__ == "__main__":
    run_single_model(predict, "linear_rain", __doc__)
