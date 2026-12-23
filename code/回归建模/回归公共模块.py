"""回归设计矩阵、最小二乘估计、预测与分组误差。"""

import numpy as np
import pandas as pd

from 公共模块.数据与特征 import (
    additive_design_columns, fitting_sample, label_samples, passenger_thresholds, scenario_masks,
)
from 公共模块.项目配置 import GROUPS, HISTORY_FIELDS, KEY


def additive_design_matrix(data, *, include_holidays=True):
    columns, _, _ = additive_design_columns(data, include_holidays=include_holidays)
    return np.column_stack(columns)


def least_squares(design, actual):
    coefficients, _, rank, _ = np.linalg.lstsq(design, actual, rcond=None)
    if rank != design.shape[1]:
        raise ValueError("The regression designs must have full column rank.")
    return coefficients


def prediction_frame(validation):
    predictions = validation[KEY].copy()
    if "passengers" in validation:
        predictions["actual_passengers"] = validation["passengers"]
    return predictions


def fit_regression(training, design_matrix, *, include_rain):
    """所有回归方案使用同一批完整训练记录，历史量按训练期尺度标准化。"""
    sample = fitting_sample(training)
    center = sample[HISTORY_FIELDS].mean()
    scale = sample[HISTORY_FIELDS].std(ddof=1)
    if not np.isfinite(scale).all() or scale.le(0).any():
        raise ValueError("训练期历史客流的标准差必须为有限正数")
    sample[HISTORY_FIELDS] = (sample[HISTORY_FIELDS] - center) / scale
    x = design_matrix(sample)
    y = sample.passengers.to_numpy()
    params = {"history_center": center.to_dict(), "history_scale": scale.to_dict()}
    if include_rain:
        params["fallback"] = least_squares(x, y).tolist()
        x = np.column_stack([x, sample.rain_high])
    params["coefficients"] = least_squares(x, y).tolist()
    return params


def predict_regression(rows, model, design_matrix):
    """用保存的标准化参数和系数预测，无须提供目标日实测人次。"""
    data = rows.copy()
    data[HISTORY_FIELDS] = ((data[HISTORY_FIELDS] - pd.Series(model["history_center"]))
                            / pd.Series(model["history_scale"]))
    x = design_matrix(data)
    beta = np.asarray(model["coefficients"])
    if "fallback" in model:
        known = data.rain_high.notna().to_numpy()
        y = x @ np.asarray(model["fallback"])
        xr = np.column_stack([x[known], data.loc[known, "rain_high"]])
        y[known] = xr @ beta
    else:
        y = x @ beta
    if not np.isfinite(y).all():
        raise ValueError("预测需要完整的历史客流")
    return np.maximum(0, y)


def score_predictions(
    training, validation, predictions, *, prediction_fields,
    include_holiday_union=False, extra_masks=None,
):
    actual_high = label_samples(validation, passenger_thresholds(training)).actual_high.to_numpy()
    masks = scenario_masks(validation)
    if not include_holiday_union:
        masks.pop("either_holiday")
    if extra_masks:
        masks.update(extra_masks)
    scopes = [("overall", "", "", np.ones(len(validation), dtype=bool))]
    for point, direction in GROUPS:
        rows = validation["control_point"].eq(point) & validation["direction"].eq(direction)
        if rows.any():
            scopes.append(("port_direction", point, direction, rows.to_numpy()))
    scopes.extend((scope, "", "", rows.to_numpy()) for scope, rows in masks.items())

    errors = (
        predictions[list(prediction_fields.values())].to_numpy()
        - predictions["actual_passengers"].to_numpy()[:, None]
    )
    records = []
    for scope, point, direction, rows in scopes:
        n_days = validation.loc[rows, "date"].nunique()
        n_rows = rows.sum()
        n_actual_high = actual_high[rows].sum()
        for index, model in enumerate(prediction_fields):
            differences = errors[rows, index]
            records.append({
                "scope": scope,
                "control_point": point,
                "direction": direction,
                "model": model,
                "n_days": n_days,
                "n_rows": n_rows,
                "n_actual_high": n_actual_high,
                "mae": np.abs(differences).mean() if n_rows else np.nan,
                "rmse": np.sqrt(np.square(differences).mean()) if n_rows else np.nan,
            })
    return pd.DataFrame(records)
