"""Add direction-specific holiday-eve and return-day effects."""

from 逻辑回归公共模块 import predict_from_parameters as logistic_scores
from 预警优化公共模块 import (
    add_holiday_timing,
    holiday_calendar,
    predict_optimized,
    run_optimized_scheme,
)

SCHEME = "加假期前后及入出境方向"


def predict(_training, fitting, validation, *, weekday_interaction=True):
    return predict_optimized(fitting, validation, holiday_timing=True,
                             weekday_interaction=weekday_interaction)


def predict_from_parameters(rows, parameters):
    return logistic_scores(add_holiday_timing(rows, holiday_calendar()), parameters)


if __name__ == "__main__":
    run_optimized_scheme(predict, SCHEME)
