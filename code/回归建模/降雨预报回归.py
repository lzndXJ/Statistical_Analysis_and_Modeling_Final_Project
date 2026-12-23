"""在节假日回归中加入目标日降雨概率预报。"""

from 回归公共模块 import additive_design_matrix as design_matrix
from 回归公共模块 import fit_regression, predict_regression, prediction_frame

SCHEME = "降雨预报回归"


def fit(training):
    return fit_regression(training, design_matrix, include_rain=True)


def predict_from_parameters(rows, model):
    return predict_regression(rows, model, design_matrix)


def predict(training, validation):
    return prediction_frame(validation).assign(
        pred_linear_rain=predict_from_parameters(validation, fit(training))
    )
