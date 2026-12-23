"""口岸方向、星期几和历史客流。"""

from 回归公共模块 import additive_design_matrix
from 回归公共模块 import fit_regression, predict_regression, prediction_frame

SCHEME = "历史客流回归"


def design_matrix(data):
    return additive_design_matrix(data, include_holidays=False)


def fit(training):
    return fit_regression(training, design_matrix, include_rain=False)


def predict_from_parameters(rows, model):
    return predict_regression(rows, model, design_matrix)


def predict(training, validation):
    return prediction_frame(validation).assign(
        pred_linear_history=predict_from_parameters(validation, fit(training))
    )
