"""筛选基于历史客流预测误差的贝叶斯方案，并复核四种方案的预警结果。"""

import argparse
import json
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr
from threadpoolctl import threadpool_limits

import 客流引导融合模型 as guided
from 分类评估公共模块 import CLASSIFICATION_OUTPUT, PREDICTORS, read_frozen_parameters
from 分类改进模型 import HISTORY_SETS, SCORERS, logistic_design, prepare_panel, time_weights
from 融合子模型训练 import (
    VALIDATION_CHECK_START, development_data, inputs_fingerprint, shared_limit,
)
from 回归公共模块 import TEST_END, TEST_START, TRAIN_END, VALIDATION_END, prepare_train_test
from 高客流预警 import label_samples
from 预警评价 import AlertScores, alert_flags, grouped_metrics, write_outputs

OUTPUT = CLASSIFICATION_OUTPUT
BAYES_SCHEME = "误差分布贝叶斯"
SCHEMES = (*PREDICTORS, guided.GUIDED, BAYES_SCHEME)
CHOICES_FILE = "误差分布贝叶斯参数.json"
SEARCH_FILE = "贝叶斯验证筛选前30项.csv"
METRICS_FILE = "四方案分组指标.csv"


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
    """Estimate the probability that the passenger forecast plus its error reaches P80."""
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
    design = logistic_design(panel, spec)
    with_rain = np.column_stack([design, panel["rain"]])
    models = {}
    for branch, matrix in (("with_rain", with_rain), ("without_rain", design)):
        fitted = guided.training_estimate(matrix, target, weights, panel, spec["penalty"])
        models[branch] = {**fitted, "errors": (target - level_scores(matrix, fitted)).tolist()}
    return {"branches": models, "weights": weights.tolist(),
            "train_group": panel["group"].tolist(), "train_kind": panel["kind"].tolist()}


def forecast_levels(panel, fit, spec):
    rain = panel["rain"]
    available = np.isfinite(rain)
    design = logistic_design(panel, spec)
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


def original_bayes_scores(panel, references):
    reference = references["改进贝叶斯"]
    return SCORERS["改进贝叶斯"](panel, reference["spec"], reference["estimate"])


def mixed_probability(panel, demand, bayes, spec):
    weight = np.where(panel["kind"] == 0, spec["weekday_mix"], spec["other_mix"])
    return (1 - weight) * demand + weight * bayes


def search(fitting, validation, references, limit):
    panel, validating = prepare_panel(fitting), prepare_panel(validation)
    target = fitting["passengers"].to_numpy() / fitting["min_high_passengers"].to_numpy()
    y = validation["actual_high"].to_numpy(dtype=bool)
    early = validation["date"].lt(VALIDATION_CHECK_START).to_numpy()
    early_limit = int(early.sum()) * limit // len(early)
    bayes = original_bayes_scores(validating, references)
    weights = {age: time_weights(fitting, age) for age in (0, 90, 180, 270)}
    mixes = [(value, value) for value in (0, .10, .20, .30, .45, .60, .80)]
    mixes.extend((weekday, other) for weekday, other in product((.15, .30, .50, .70), (0, .15, .30, .45))
                 if weekday > other)
    results, best, best_rank = [], None, None
    for history, terms in product(HISTORY_SETS, ("相加", "口岸星期交互", "日期类型与客流交互")):
        for age, penalty in product(weights, (0.3, 3.0, 15.0, 60.0)):
            demand_spec = {"history": history, "terms": terms, "half_life_days": age, "penalty": penalty}
            fit = fit_errors(panel, target, weights[age], demand_spec)
            levels, available = forecast_levels(validating, fit, demand_spec)
            for variance, distribution in product(("global", "kind", "group", "group_kind"), ("正态", "经验频率")):
                for pooling in ((24,) if variance == "global" else (12, 36, 90)):
                    error_spec = {**demand_spec, "variance": variance, "pooling": pooling, "distribution": distribution}
                    demand = risk_from_errors(validating, fit, error_spec, levels, available)
                    for weekday, other in mixes:
                        spec = {**error_spec, "weekday_mix": weekday, "other_mix": other}
                        probability = mixed_probability(validating, demand, bayes, spec)
                        cutoff = shared_limit(probability, limit)
                        f2, alerts, tp, fp = guided.alert_counts(probability, y, cutoff)
                        early_cut = shared_limit(probability[early], early_limit)
                        late = guided.alert_counts(probability[~early], y[~early], early_cut)[0]
                        rank = (f2, late, -fp)
                        results.append({**spec, "alert_threshold": cutoff, "f2": f2,
                                        "late_validation_f2": late, "n_alerts": alerts, "tp": tp, "fp": fp})
                        if best_rank is None or rank > best_rank:
                            best_rank = rank
                            best = {"spec": spec, "fit": fit, "alert_threshold": cutoff}
    ranking = pd.DataFrame(results).sort_values(
        ["f2", "late_validation_f2", "fp"], ascending=[False, False, True], kind="stable"
    )
    return best, ranking


def dependency_snapshot():
    initial, references_fingerprint = guided.locked_references()
    path = CLASSIFICATION_OUTPUT / guided.CHOICES_FILE
    payload = path.read_bytes()
    record = json.loads(payload)
    inputs = inputs_fingerprint()
    if record["inputs"] != inputs or record["initial_parameters_sha256"] != references_fingerprint:
        raise ValueError("客流引导方案的选型记录与当前输入不一致。")
    fingerprints = {"inputs": inputs, "first_round": references_fingerprint,
                    "guided": sha256(payload.replace(b"\r\n", b"\n")).hexdigest()}
    return initial, record["model"], fingerprints


def select(output):
    original = read_frozen_parameters()
    references, _, fingerprints = dependency_snapshot()
    fitting, validation = development_data(original)
    limit = original["validation_alert_limit"]
    with threadpool_limits(limits=1):
        selected, ranking = search(fitting, validation, references, limit)
    if dependency_snapshot()[2] != fingerprints:
        raise ValueError("选型期间输入发生变化。")
    best = ranking.iloc[0]
    print(f"验证期筛选 {len(ranking):,} 组。整体 F₂ {best.f2:.6f}，预警 {int(best.n_alerts)} 条。")
    print(selected["spec"], repr(selected["alert_threshold"]))
    payload = {"fingerprints": fingerprints, "training_end": TRAIN_END.date().isoformat(),
               "validation_end": VALIDATION_END.date().isoformat(), "validation_alert_limit": limit,
               "n_candidates": len(ranking), "model": selected}
    write_outputs(output, {CHOICES_FILE: json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                           SEARCH_FILE: ranking.head(30)})


def score_period(original, references, guide, selected, rows, period):
    definition = original["models"]
    panel = prepare_panel(rows)
    config, fit = selected["spec"], selected["fit"]
    levels, present = forecast_levels(panel, fit, config)
    demand = risk_from_errors(panel, fit, config, levels, present)
    outputs = {
        name: (predict(rows, definition[name]["parameters"]),
               definition[name]["shared_limit_alert_threshold"])
        for name, predict in PREDICTORS.items()
    }
    outputs[guided.GUIDED] = (guided.score_guided(panel, references, guide), guide["alert_threshold"])
    outputs[BAYES_SCHEME] = (mixed_probability(panel, demand, original_bayes_scores(panel, references), config),
                             selected["alert_threshold"])
    predictions = []
    for name, (probabilities, cutoff) in outputs.items():
        if probabilities.shape != (len(rows),) or not (
            np.isfinite(probabilities) & (probabilities >= 0) & (probabilities <= 1)
        ).all():
            raise ValueError(f"{name}须对每条目标记录提供一个有效概率。")
        if period == "验证期" and alert_flags(probabilities, cutoff).sum() > original["validation_alert_limit"]:
            raise ValueError(f"{name}验证期预警数超过上限。")
        run = AlertScores(original["percentile"], name, probabilities)
        predictions.append((run, cutoff))
    return predictions


def evaluate_period(original, references, guide, selected, rows, period):
    predictions = score_period(original, references, guide, selected, rows, period)
    return [
        {"period": period, **record}
        for run, cutoff in predictions
        for record in grouped_metrics(rows, run, cutoff, stage="验证期锁定门槛")
    ]


def load_selection(output):
    original = read_frozen_parameters()
    references, guide, fingerprints = dependency_snapshot()
    frozen = json.loads((output / CHOICES_FILE).read_text(encoding="utf-8"))
    if frozen["fingerprints"] != fingerprints or frozen["validation_end"] != VALIDATION_END.date().isoformat():
        raise ValueError("评估输入与验证期锁定的误差分布版本不一致。")
    return original, references, guide, frozen


def validation_predictions(output=OUTPUT):
    original, references, guide, frozen = load_selection(output)
    _, validation = development_data(original)
    with threadpool_limits(limits=1):
        predictions = score_period(original, references, guide, frozen["model"], validation, "验证期")
    if dependency_snapshot()[2] != frozen["fingerprints"]:
        raise ValueError("计算验证期预测期间输入发生变化。")
    return validation, predictions


def test_predictions(output=OUTPUT):
    original, references, guide, frozen = load_selection(output)
    _, test = prepare_train_test()
    test = label_samples(test, pd.DataFrame(original["passenger_thresholds"]))
    with threadpool_limits(limits=1):
        predictions = score_period(original, references, guide, frozen["model"], test, "测试期")
    if dependency_snapshot()[2] != frozen["fingerprints"]:
        raise ValueError("计算测试期预测期间输入发生变化。")
    return test, predictions


def evaluate(output):
    original, references, guide, frozen = load_selection(output)
    _, validation = development_data(original)
    _, test = prepare_train_test()
    test = label_samples(test, pd.DataFrame(original["passenger_thresholds"]))
    with threadpool_limits(limits=1):
        metrics = pd.DataFrame([
            *evaluate_period(original, references, guide, frozen["model"], validation, "验证期"),
            *evaluate_period(original, references, guide, frozen["model"], test, "测试期"),
        ])
    if dependency_snapshot()[2] != frozen["fingerprints"]:
        raise ValueError("评估期间输入发生变化。")
    columns = ["period", "scheme", "n_rows", "n_actual_high", "n_alerts", "tp", "fp", "fn", "f2", "roc_auc"]
    print(f"固定测试期 {TEST_START:%Y-%m-%d} 至 {TEST_END:%Y-%m-%d}")
    print(metrics.loc[metrics["scope"].eq("全部记录"), columns].to_string(
        index=False, float_format="{:.6f}".format
    ))
    write_outputs(output, {METRICS_FILE: metrics})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("筛选", "评估"))
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.stage == "筛选":
        select(args.output_dir)
    else:
        evaluate(args.output_dir)


if __name__ == "__main__":
    main()
