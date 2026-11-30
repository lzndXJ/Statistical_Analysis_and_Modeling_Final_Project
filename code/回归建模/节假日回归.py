"""Validate the linear regression with holiday and mainland makeup-workday flags."""

from 回归公共模块 import (
    additive_design_matrix,
    fit_and_predict_regressions,
    run_single_model,
)


def predict(training, validation):
    predictions, _, _ = fit_and_predict_regressions(
        training, validation, additive_design_matrix, include_rain=False,
    )
    return predictions.rename(columns={"pred_linear": "pred_linear_holiday"})


if __name__ == "__main__":
    run_single_model(predict, "linear_holiday", __doc__, prediction_field="pred_linear_holiday")
