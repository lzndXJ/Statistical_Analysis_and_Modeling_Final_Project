"""Validate the regression using port direction, weekday and historical traffic."""

from functools import partial

from 回归公共模块 import (
    additive_design_matrix,
    fit_and_predict_regressions,
    run_single_model,
)


def predict(training, validation):
    design_matrix = partial(additive_design_matrix, include_holidays=False)
    predictions, _, _ = fit_and_predict_regressions(
        training, validation, design_matrix, include_rain=False,
    )
    return predictions.rename(columns={"pred_linear": "pred_linear_history"})


if __name__ == "__main__":
    run_single_model(predict, "linear_history", __doc__, prediction_field="pred_linear_history")
