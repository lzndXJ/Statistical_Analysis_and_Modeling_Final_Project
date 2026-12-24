"""星期交互降雨回归，按训练期残差修正节前工作日的出境客流。"""

import numpy as np
import pandas as pd

from 公共模块.数据与特征 import additive_design_columns, fitting_sample, ordinary_day_mask, read_holiday_calendar
from 公共模块.项目配置 import HOLIDAY_FIELDS
from 回归公共模块 import fit_regression, predict_regression, prediction_frame

SCHEME = "星期交互降雨回归"


def design_matrix(data):
    columns, group_indicators, weekday_indicators = additive_design_columns(data)
    columns.extend(
        group & weekday
        for group in group_indicators
        for weekday in weekday_indicators
    )
    return np.column_stack(columns)


def predict_baseline(training, validation):
    """用于比较的未修正模型。"""
    params = fit_regression(training, design_matrix, include_rain=True)
    return prediction_frame(validation).assign(
        pred_linear_rain=predict_regression(validation, params, design_matrix)
    )


def preholiday_departures(data, *, next_holiday=None):
    """目标日为普通工作日、下一自然日香港或内地放假，且方向为出境。"""
    if next_holiday is None:
        calendar = read_holiday_calendar()
        holiday = calendar[HOLIDAY_FIELDS].eq(1).any(axis=1)
        next_holiday = (data["date"] + pd.Timedelta(days=1)).map(holiday)
        if next_holiday.isna().any():
            raise ValueError("节前出境修正需要覆盖目标日次日的假期日历")
    return (ordinary_day_mask(data) & data["is_weekend"].eq(0)
            & next_holiday & data["direction"].eq("departure"))


def fit(training):
    """修正量只根据共同拟合样本中节前工作日的出境残差计算。"""
    params = fit_regression(training, design_matrix, include_rain=True)
    train = fitting_sample(training)
    sample = train.loc[preholiday_departures(train)]
    if sample.empty:
        raise ValueError("训练样本中缺少节前工作日出境记录")
    fitted = predict_regression(sample, params, design_matrix)
    params["correction_count"] = len(sample)
    params["correction"] = float((sample.passengers.to_numpy() - fitted).mean())
    return params


def predict_from_parameters(rows, model, *, corrected=True, next_holiday=None):
    """单日情景可传入次日放假标记，训练和回测仍查归档日历。"""
    y = predict_regression(rows, model, design_matrix)
    if corrected:
        y = y + preholiday_departures(rows, next_holiday=next_holiday).to_numpy() * model["correction"]
    return y


def predict(training, validation):
    return prediction_frame(validation).assign(
        pred_linear_rain=predict_from_parameters(validation, fit(training))
    )
