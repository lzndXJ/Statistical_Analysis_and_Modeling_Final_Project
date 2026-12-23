"""Fit and score the shared binary logistic regression variants."""

import warnings

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

from 公共模块.数据与特征 import additive_design_columns
from 公共模块.项目配置 import GROUPS, HISTORY_FIELDS, HOLIDAY_FLAGS

L2_STRENGTH_INVERSE = 1.0
MAX_ITERATIONS = 1000
TOLERANCE = 1e-8

GROUP_TERMS = [f"口岸方向={point}/{direction}" for point, direction in GROUPS[1:]]
WEEKDAY_TERMS = [f"星期={day}" for day in range(2, 8)]


def standardized(rows, center, scale):
    normalized = rows.copy()
    normalized[HISTORY_FIELDS] = (rows[HISTORY_FIELDS] - center) / scale
    return normalized


def design(rows, *, rain, weekday_interaction, extra_columns=(), group_lag_7=False):
    columns, groups, weekdays = additive_design_columns(rows)
    values = columns[1:]
    if rain:
        values.append(rows["rain_high"].to_numpy(dtype=float))
    if weekday_interaction:
        values.extend(group & weekday for group in groups for weekday in weekdays)
    values.extend(rows[column].to_numpy(dtype=float) for column in extra_columns)
    if group_lag_7:
        lag_7 = rows["lag_7"].to_numpy()
        values.extend(lag_7 * group for group in groups)
    return np.column_stack(values)


def fit_estimate(fitting, *, rain, weekday_interaction, extra_columns=(), group_lag_7=False):
    classifier = LogisticRegression(
        penalty="l2", C=L2_STRENGTH_INVERSE, solver="lbfgs", fit_intercept=True,
        max_iter=MAX_ITERATIONS, tol=TOLERANCE,
    )
    features = design(fitting, rain=rain, weekday_interaction=weekday_interaction,
                      extra_columns=extra_columns, group_lag_7=group_lag_7)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        classifier.fit(features, fitting["actual_high"].to_numpy(dtype=int))
    terms = [*GROUP_TERMS, *WEEKDAY_TERMS, *HOLIDAY_FLAGS, *HISTORY_FIELDS]
    if rain:
        terms.append("rain_high")
    if weekday_interaction:
        terms.extend(f"{group} × {weekday}" for group in GROUP_TERMS for weekday in WEEKDAY_TERMS)
    terms.extend(extra_columns)
    if group_lag_7:
        terms.extend(f"{group} × lag_7" for group in GROUP_TERMS)
    estimate = {
        "rain": rain,
        "weekday_interaction": weekday_interaction,
        "feature_names": terms,
        "intercept": float(classifier.intercept_[0]),
        "coefficients": classifier.coef_[0].tolist(),
        "iterations": int(classifier.n_iter_[0]),
    }
    if extra_columns:
        estimate["extra_columns"] = list(extra_columns)
    if group_lag_7:
        estimate["group_lag_7"] = True
    return estimate


def score_estimate(rows, estimate):
    features = design(rows, rain=estimate["rain"], weekday_interaction=estimate["weekday_interaction"],
                      extra_columns=estimate.get("extra_columns", ()),
                      group_lag_7=estimate.get("group_lag_7", False))
    return expit(features @ estimate["coefficients"] + estimate["intercept"])


def predict_from_parameters(rows, parameters):
    center = pd.Series(parameters["history_center"])
    scale = pd.Series(parameters["history_scale"])
    normalized = standardized(rows, center, scale)
    estimate = parameters["estimate"]
    if not estimate["rain"]:
        return score_estimate(normalized, estimate)

    available = normalized["rain_high"].notna().to_numpy()
    probabilities = np.empty(len(rows), dtype=float)
    probabilities[available] = score_estimate(normalized.loc[available], estimate)
    probabilities[~available] = score_estimate(normalized.loc[~available], parameters["fallback"])
    return probabilities


def fit_and_predict(fitting, validation, *, rain=False, weekday_interaction=False,
                    extra_columns=(), group_lag_7=False):
    center = fitting[HISTORY_FIELDS].mean()
    scale = fitting[HISTORY_FIELDS].std(ddof=1)
    if not np.isfinite(center).all() or not np.isfinite(scale).all() or scale.le(0).any():
        raise ValueError("The fitting sample must provide finite means and positive history scales.")
    normalized = standardized(fitting, center, scale)
    design_options = {
        "weekday_interaction": weekday_interaction,
        "extra_columns": extra_columns,
        "group_lag_7": group_lag_7,
    }
    parameters = {
        "kind": "logistic",
        "n_rows": len(normalized),
        "solver": "lbfgs",
        "penalty": "l2",
        "C": L2_STRENGTH_INVERSE,
        "max_iter": MAX_ITERATIONS,
        "tol": TOLERANCE,
        "history_center": center.to_dict(),
        "history_scale": scale.to_dict(),
        "estimate": fit_estimate(normalized, rain=rain, **design_options),
    }
    if rain:
        parameters["fallback"] = fit_estimate(normalized, rain=False, **design_options)
    return predict_from_parameters(validation, parameters), parameters


SCHEME = "逻辑回归"


def predict(_training, fitting, validation):
    return fit_and_predict(fitting, validation, rain=True)
