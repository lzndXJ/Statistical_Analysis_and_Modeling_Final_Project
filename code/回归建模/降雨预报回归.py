"""Validate the original linear regression with the rainfall forecast."""

from 回归公共模块 import additive_design_matrix as design_matrix
from 回归公共模块 import fit_and_predict_regressions, run_single_model


def predict(training, validation):
    predictions, _, _ = fit_and_predict_regressions(training, validation, design_matrix)
    return predictions


if __name__ == "__main__":
    run_single_model(predict, "linear_rain", __doc__)
