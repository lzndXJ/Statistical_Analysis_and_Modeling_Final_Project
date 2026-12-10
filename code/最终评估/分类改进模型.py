"""训练两类改进分类模型，特征仅使用目标日日历、归档预报与 D−2 及更早客流。"""

from itertools import product

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

from 回归公共模块 import GROUP_FIELDS, GROUPS, HISTORY_PATH, HOLIDAY_FLAGS, read_counts
from 预警优化公共模块 import CALENDAR_PATH, HOLIDAY_COLUMNS, add_holiday_timing, holiday_calendar
from 朴素贝叶斯分类 import GROUP_CODES

HISTORY_SETS = {
    "三项相对客流": ("relative_lag_2", "relative_lag_7", "relative_recent"),
    "同星期历史": ("relative_lag_2", "relative_lag_7", "relative_recent", "same_weekday", "weekly_change"),
    "同类日期历史": ("relative_lag_2", "relative_lag_7", "relative_recent", "same_weekday", "same_day_type",
                  "matching_weekday"),
    "同类历史及变化": ("relative_lag_2", "relative_lag_7", "relative_recent", "same_weekday", "same_day_type",
                   "matching_weekday", "weekly_change", "recent_change", "same_type_high_share"),
}
BANDS = (0.55, 0.70, 0.80, 0.90, 0.97, 1.02, 1.10, 1.25)


def day_type(flags, weekend):
    holiday = flags[:, :2].any(axis=1)
    makeup = flags[:, 2].astype(bool)
    return np.select([holiday, makeup, weekend], [2, 3, 1], default=0)


def history_features(rows):
    """Build each historical window by date and by port direction, with earlier-date fallbacks."""
    history = read_counts(HISTORY_PATH, end_date=rows["date"].max()).set_index(
        ["date", *GROUP_FIELDS]
    )["passengers"]
    calendar = pd.read_csv(CALENDAR_PATH, parse_dates=["date"]).set_index("date")
    lags = range(2, 30)
    keys = rows[GROUP_FIELDS]
    history_counts, past_types = [], []
    for lag in lags:
        dates = rows["date"] - pd.Timedelta(days=lag)
        index = pd.MultiIndex.from_arrays([dates, keys["control_point"], keys["direction"]])
        history_counts.append(history.reindex(index).to_numpy(dtype=float))
        past = calendar.reindex(dates)
        types = day_type(past[HOLIDAY_FLAGS].fillna(0).to_numpy(dtype=bool), past["is_weekend"].eq(1))
        past_types.append(types)

    cutoff = rows["min_high_passengers"].to_numpy(dtype=float)
    relative = np.column_stack(history_counts) / cutoff[:, None]
    steps = np.column_stack(past_types)
    types = day_type(rows[HOLIDAY_FLAGS].to_numpy(dtype=bool), rows["is_weekend"].eq(1))
    matching = (steps == types[:, None]) & np.isfinite(relative)
    same_week_indices = np.array([7, 14, 21, 28]) - 2
    same_week = relative[:, same_week_indices]
    week_weights = np.array([4.0, 3.0, 2.0, 1.0])
    same_weekday = masked_average(same_week, np.isfinite(same_week) * week_weights,
                                  rows["lag_7"].to_numpy() / cutoff)
    same_day_type = masked_average(relative, matching / np.sqrt(np.array(list(lags))), same_weekday)
    matching_weekday = masked_average(same_week, matching[:, same_week_indices] * week_weights,
                                      same_weekday)
    recent = rows["mean_d2_d8"].to_numpy() / cutoff
    preceding = masked_average(relative[:, 7:14], np.isfinite(relative[:, 7:14]), recent)
    past_week = masked_average(same_week[:, 1:], np.isfinite(same_week[:, 1:]), same_weekday)
    return {
        "relative_lag_2": rows["lag_2"].to_numpy() / cutoff,
        "relative_lag_7": rows["lag_7"].to_numpy() / cutoff,
        "relative_recent": recent,
        "same_weekday": same_weekday,
        "same_day_type": same_day_type,
        "matching_weekday": matching_weekday,
        "weekly_change": rows["lag_7"].to_numpy() / cutoff - past_week,
        "recent_change": recent - preceding,
        "same_type_high_share": masked_average(relative >= 1, matching, same_weekday >= 1),
    }


def masked_average(values, weights, fallback):
    totals = weights.sum(axis=1)
    numerator = (np.where(weights > 0, values, 0.0) * weights).sum(axis=1)
    return np.divide(numerator, totals, out=np.asarray(fallback, dtype=float).copy(), where=totals > 0)


def prepare_panel(rows, *, history=None, calendar=None):
    group = pd.MultiIndex.from_frame(rows[GROUP_FIELDS]).map(GROUP_CODES).to_numpy(dtype=int)
    weekday = rows["weekday"].to_numpy(dtype=int) - 1
    holiday = rows[HOLIDAY_FLAGS].to_numpy(dtype=int)
    kind = day_type(holiday, rows["is_weekend"].eq(1))
    rain = rows["rain_high"].to_numpy(dtype=float)
    calendar = holiday_calendar() if calendar is None else calendar
    timing = add_holiday_timing(rows, calendar)[list(HOLIDAY_COLUMNS)].to_numpy(dtype=int)
    return {
        "group": group, "weekday": weekday, "kind": kind, "holiday": holiday,
        "timing": timing, "rain": rain, "history": history_features(rows) if history is None else history,
    }


def time_weights(rows, half_life):
    age = (rows["date"].max() - rows["date"]).dt.days.to_numpy()
    weights = np.exp2(-age / half_life) if half_life else np.ones(len(rows))
    return weights / weights.mean()


def context_ids(panel, context):
    if context == "日期类型":
        return panel["kind"], 4
    if context == "星期":
        return panel["weekday"], 7
    if context == "口岸与星期":
        return 7 * panel["group"] + panel["weekday"], 7 * len(GROUPS)
    raise ValueError(f"Unknown context: {context}")


def bayes_inputs(panel, spec):
    context, count = context_ids(panel, spec["context"])
    numeric = np.column_stack([panel["history"][name] for name in HISTORY_SETS[spec["history"]]])
    holidays = panel["holiday"] @ (2 ** np.arange(len(HOLIDAY_FLAGS)))
    adjacent = panel["timing"][:, :2] @ np.array([1, 2])
    # A missing forecast omits its likelihood factor when scoring.
    rain = np.where(np.isfinite(panel["rain"]), panel["rain"], -1).astype(int)
    categories = [(holidays, 8), (adjacent, 4), (rain, 2)]
    if spec["context"] != "口岸与星期":
        categories.insert(0, (panel["group"], len(GROUPS)))
    if spec["distribution"] == "分档":
        for name, values in zip(HISTORY_SETS[spec["history"]], numeric.T, strict=True):
            boundaries = (-0.10, -0.03, 0.03, 0.10) if name.endswith("_change") else BANDS
            if name.endswith("_share"):
                boundaries = (0.1, 0.3, 0.5, 0.7, 0.9)
            categories.append((np.digitize(values, boundaries), len(boundaries) + 1))
    return context, count, numeric, categories


def bayes_fit(panel, actual, weights, spec):
    context, count, numeric, categories = bayes_inputs(panel, spec)
    observed = np.zeros((count, 2))
    np.add.at(observed, (context, actual), weights)
    strength = spec["pooling"]
    prior = (observed.sum(axis=0) + 1) / (weights.sum() + 2)
    class_prior = (observed + strength * prior) / (observed.sum(axis=1, keepdims=True) + strength)
    likelihoods = []
    for feature, levels in categories:
        valid = feature >= 0
        totals = np.zeros((count, 2, levels))
        np.add.at(totals, (context[valid], actual[valid], feature[valid]), weights[valid])
        aggregate = totals.sum(axis=0) + 1
        pooled = aggregate / aggregate.sum(axis=1, keepdims=True)
        likelihood = (totals + strength * pooled) / (totals.sum(axis=2, keepdims=True) + strength)
        likelihoods.append(np.log(likelihood).tolist())
    result = {"class_log_prior": np.log(class_prior).tolist(), "category_log_likelihood": likelihoods}
    if spec["distribution"] == "联合正态":
        # A joint density models correlated lagged volumes within the same traffic class.
        means, covariance = [], []
        numeric_scale = np.maximum(numeric.std(axis=0), 1e-6)
        scaled = numeric / numeric_scale
        for label in (0, 1):
            active = actual == label
            values, label_weights = scaled[active], weights[active]
            pooled_mean = np.average(values, axis=0, weights=label_weights)
            mean = np.tile(pooled_mean * strength, (count, 1))
            np.add.at(mean, context[active], values * label_weights[:, None])
            mean /= observed[:, label, None] + strength
            residual = values - mean[context[active]]
            empirical = (residual.T * label_weights) @ residual / label_weights.sum()
            covariance.append(0.85 * empirical + 0.15 * np.diag(np.diag(empirical)) + 1e-6 * np.eye(values.shape[1]))
            means.append(mean)
        result["scale"] = numeric_scale.tolist()
        result["mean"] = np.asarray(means).tolist()
        result["covariance"] = np.asarray(covariance).tolist()
    return result


def bayes_predict(panel, spec, estimate):
    context, _, numeric, categories = bayes_inputs(panel, spec)
    joint = np.asarray(estimate["class_log_prior"])[context].copy()
    for (feature, _), table in zip(categories, estimate["category_log_likelihood"], strict=True):
        valid = feature >= 0
        entries = np.asarray(table).transpose(0, 2, 1)
        joint[valid] += entries[context[valid], feature[valid]]
    if spec["distribution"] == "联合正态":
        values = numeric / estimate["scale"]
        for label, (mean, covariance) in enumerate(zip(estimate["mean"], estimate["covariance"], strict=True)):
            residual = values - np.asarray(mean)[context]
            factor = np.linalg.cholesky(covariance)
            scaled = np.linalg.solve(factor, residual.T)
            joint[:, label] -= 0.5 * np.square(scaled).sum(axis=0) + np.log(np.diag(factor)).sum()
    return expit(joint[:, 1] - joint[:, 0])


def logistic_design(panel, spec):
    groups = [panel["group"] == i for i in range(1, len(GROUPS))]
    weekdays = [panel["weekday"] == i for i in range(1, 7)]
    names = HISTORY_SETS[spec["history"]]
    history = [panel["history"][name] for name in names]
    columns = [*groups, *weekdays, panel["holiday"], panel["timing"], *history]
    if spec["terms"] != "相加":
        columns.extend(group & weekday for group in groups for weekday in weekdays)
    if spec["terms"] == "日期类型与客流交互":
        kind = panel["kind"]
        volumes = [panel["history"][name] - 1 for name in names if name in
                   {"relative_lag_7", "relative_recent", "same_day_type", "matching_weekday"}]
        columns.extend(volume * (kind == day) for volume in volumes for day in (1, 2, 3))
        columns.extend(np.maximum(volume, 0) for volume in volumes)
    return np.column_stack(columns)


def logistic_fit(panel, actual, weights, spec):
    base = logistic_design(panel, spec)
    result = {}
    for key, features in [("with_rain", np.column_stack([base, panel["rain"]])), ("without_rain", base)]:
        center, scale = features.mean(axis=0), features.std(axis=0)
        continuous = ~np.isin(features, [0, 1]).all(axis=0)
        center = np.where(continuous, center, 0)
        scale = np.where(continuous & (scale > 0), scale, 1)
        model = LogisticRegression(C=spec["C"], tol=1e-8, max_iter=1000)
        model.fit((features - center) / scale, actual, sample_weight=weights)
        result[key] = {
            "center": center.tolist(), "scale": scale.tolist(),
            "intercept": float(model.intercept_[0]), "coefficients": model.coef_[0].tolist(),
        }
    return result


def logistic_predict(panel, spec, estimate):
    base = logistic_design(panel, spec)
    rain = panel["rain"]
    available = np.isfinite(rain)
    scores = np.empty(len(rain))
    for key, mask, features in [
        ("with_rain", available, np.column_stack([base[available], rain[available]])),
        ("without_rain", ~available, base[~available]),
    ]:
        params = estimate[key]
        linear = (features - params["center"]) / params["scale"]
        scores[mask] = expit(linear @ params["coefficients"] + params["intercept"])
    return scores


def candidate_specs(family):
    if family == "改进贝叶斯":
        names = ("history", "context", "distribution", "pooling", "half_life_days")
        values = product(HISTORY_SETS, ("日期类型", "星期", "口岸与星期"), ("分档", "联合正态"),
                         (12, 48), (0, 270))
    elif family == "改进逻辑回归":
        names = ("history", "terms", "C", "half_life_days")
        values = product(HISTORY_SETS, ("相加", "口岸星期交互", "日期类型与客流交互"),
                         (0.05, 0.2, 1.0, 4.0), (0, 270))
    else:
        raise ValueError(f"Unknown family: {family}")
    return [dict(zip(names, parameters, strict=True)) for parameters in values]


FITTERS = {"改进贝叶斯": bayes_fit, "改进逻辑回归": logistic_fit}
SCORERS = {"改进贝叶斯": bayes_predict, "改进逻辑回归": logistic_predict}
