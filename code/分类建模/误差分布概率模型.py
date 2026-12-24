"""用岭回归估计相对客流，再由训练残差分布估计达到人数阈值的概率。"""

import numpy as np
from scipy.special import ndtr
from sklearn.linear_model import Ridge

from 分类公共模块 import demand_design, prepare_panel, time_weights

SCHEME = "误差分布概率模型"
SPEC = {
    "history": "三项相对客流", "terms": "口岸星期交互", "half_life_days": 180,
    "penalty": 0.3, "variance": "group_kind", "pooling": 12, "distribution": "正态",
}


def training_estimate(matrix, target, weight, penalty):
    center = matrix.mean(axis=0)
    scale = np.maximum(matrix.std(axis=0), 0.025)
    normalized = (matrix - center) / scale
    model = Ridge(alpha=penalty, solver="cholesky").fit(normalized, target, sample_weight=weight)
    return {
        "center": center.tolist(), "scale": scale.tolist(),
        "intercept": float(model.intercept_), "coefficients": model.coef_.tolist(),
    }


def level_scores(matrix, model):
    return (matrix - model["center"]) / model["scale"] @ model["coefficients"] + model["intercept"]


def conditional_codes(group, kind, variance):
    if variance == "group_kind":
        return 4 * group + kind
    if variance == "group":
        return group
    return kind


def survival_distribution(errors, weights, thresholds):
    indices = np.argsort(errors)
    ordered = errors[indices]
    cumulative = np.r_[0, np.cumsum(weights[indices])]
    offsets = np.searchsorted(ordered, thresholds, side="left")
    total = weights[indices].sum()
    return (total - cumulative[offsets] + 0.5) / (total + 1)


def error_probabilities(errors, weights, forecast, train_codes, score_codes, spec):
    """估计相对客流预测值与误差之和达到本方向人数线的概率。"""
    threshold = 1 - forecast
    full_mean = np.average(errors, weights=weights)
    full_scale = max(0.02, errors.std())
    if spec["distribution"] == "正态":
        base = ndtr((full_mean - threshold) / full_scale)
    else:
        base = survival_distribution(errors, weights, threshold)
    if spec["variance"] == "global" or forecast.size == 0:
        return base
    smoothing = spec["pooling"]
    output = np.empty(len(forecast))
    for code in np.unique(score_codes):
        inside, target = train_codes == code, score_codes == code
        error, weight = errors[inside], weights[inside]
        size = weight.sum()
        if spec["distribution"] == "正态":
            mean = (np.dot(error, weight) + smoothing * full_mean) / (size + smoothing)
            variance = (np.dot((error - mean) ** 2, weight) + smoothing * full_scale ** 2) / (size + smoothing)
            output[target] = ndtr((mean - threshold[target]) / max(0.02, np.sqrt(variance)))
        else:
            survival = survival_distribution(error, weight, threshold[target])
            output[target] = (size * survival + smoothing * base[target]) / (size + smoothing)
    return np.clip(output, 0, 1)


def fit_errors(panel, target, weights, spec):
    design = demand_design(panel, spec)
    with_rain = np.column_stack([design, panel["rain"]])
    models = {}
    for branch, matrix in (("with_rain", with_rain), ("without_rain", design)):
        fitted = training_estimate(matrix, target, weights, spec["penalty"])
        models[branch] = {**fitted, "errors": (target - level_scores(matrix, fitted)).tolist()}
    return {"branches": models, "weights": weights.tolist(),
            "train_group": panel["group"].tolist(), "train_kind": panel["kind"].tolist()}


def forecast_levels(panel, fit, spec):
    rain = panel["rain"]
    available = np.isfinite(rain)
    design = demand_design(panel, spec)
    levels = np.empty(len(rain))
    models = fit["branches"]
    levels[available] = level_scores(np.column_stack([design[available], rain[available]]), models["with_rain"])
    levels[~available] = level_scores(design[~available], models["without_rain"])
    return levels, available


def risk_from_errors(panel, fit, spec, levels, available):
    mode = spec["variance"]
    input_codes = conditional_codes(np.asarray(fit["train_group"]), np.asarray(fit["train_kind"]), mode)
    output_codes = conditional_codes(panel["group"], panel["kind"], mode)
    weights = np.asarray(fit["weights"])
    probability = np.empty(len(levels))
    for key, active in (("with_rain", available), ("without_rain", ~available)):
        if active.any():
            errors = np.asarray(fit["branches"][key]["errors"])
            probability[active] = error_probabilities(
                errors, weights, levels[active], input_codes, output_codes[active], spec,
            )
    return probability


def fit(fitting):
    panel = prepare_panel(fitting)
    target = fitting.passengers.to_numpy() / fitting.min_high_passengers.to_numpy()
    weights = time_weights(fitting, SPEC["half_life_days"])
    return {"spec": SPEC, "fit": fit_errors(panel, target, weights, SPEC)}


def predict_from_parameters(rows, model, *, calendar=None):
    """仅情景预测传入本次日历，缺省使用归档日历。"""
    panel = prepare_panel(rows, calendar=calendar)
    fit, spec = model["fit"], model["spec"]
    levels, available = forecast_levels(panel, fit, spec)
    return risk_from_errors(panel, fit, spec, levels, available)
