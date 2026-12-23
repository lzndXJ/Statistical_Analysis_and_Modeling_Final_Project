"""仅用训练和验证数据重现扩展方案的筛选，检查验证期边界日期的影响。"""

import json
from itertools import product

import numpy as np
import pandas as pd
from scipy.special import expit
from threadpoolctl import threadpool_limits

from 公共模块.数据与特征 import inner_validation_mask
from 公共模块.项目配置 import GROUPS, HOLIDAY_FLAGS, VALIDATION_CHECK_START
from 分类公共模块 import BANDS, HISTORY_SETS, prepare_panel, time_weights
from 高客流标签 import prepare_alert_samples
from 误差分布概率模型 import SPEC, fit_errors, forecast_levels, risk_from_errors
from 预警门槛选择 import alert_flags, best_f2_threshold, measure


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


def candidate_specs():
    names = ("history", "context", "distribution", "pooling", "half_life_days")
    values = product(HISTORY_SETS, ("日期类型", "星期", "口岸与星期"), ("分档", "联合正态"),
                     (12, 48), (0, 270))
    return [dict(zip(names, parameters, strict=True)) for parameters in values]


def validation_metrics(rows, scores):
    actual = rows["actual_high"].to_numpy()
    threshold = best_f2_threshold(actual, scores)
    quality = measure(rows, scores, threshold)
    early = rows["date"].lt(pd.Timestamp(VALIDATION_CHECK_START)).to_numpy()
    early_threshold = best_f2_threshold(actual[early], scores[early])
    later = measure(rows.loc[~early], scores[~early], early_threshold)
    return threshold, quality, later["f2"]


def search_models(fitting, validation):
    training_panel, validation_panel = prepare_panel(fitting, extended=True), prepare_panel(validation, extended=True)
    actual = fitting["actual_high"].to_numpy(dtype=int)
    results, selected = [], {}
    weights = {days: time_weights(fitting, days) for days in (0, 270)}
    with threadpool_limits(limits=1):
        family = "改进贝叶斯"
        best_rank = None
        for spec in candidate_specs():
            estimate = bayes_fit(training_panel, actual, weights[spec["half_life_days"]], spec)
            scores = bayes_predict(validation_panel, spec, estimate)
            cutoff, metrics, later_f2 = validation_metrics(validation, scores)
            results.append({
                "scheme": family, "configuration": json.dumps(spec, ensure_ascii=False),
                "alert_threshold": cutoff, **metrics, "late_validation_f2": later_f2,
            })
            rank = (metrics["f2"], later_f2, -metrics["fp"])
            if best_rank is None or rank > best_rank:
                selected[family] = {"spec": spec, "estimate": estimate, "alert_threshold": cutoff}
                best_rank = rank
        print(f"{family}选型完成。验证期 F₂ {best_rank[0]:.4f}，"
              f"分段复核 F₂ {best_rank[1]:.4f}。{selected[family]['spec']}", flush=True)
    return selected, pd.DataFrame(results)


def alert_counts(scores, actual, threshold):
    flags = alert_flags(scores, threshold)
    tp = int((flags & actual).sum())
    alerts = int(flags.sum())
    f2 = 5 * tp / (4 * int(actual.sum()) + alerts)
    return f2, alerts, tp, alerts - tp


def original_bayes_scores(panel, references):
    reference = references["改进贝叶斯"]
    return bayes_predict(panel, reference["spec"], reference["estimate"])


def mixed_probability(panel, demand, bayes, spec):
    weight = np.where(panel["kind"] == 0, spec["weekday_mix"], spec["other_mix"])
    return (1 - weight) * demand + weight * bayes


def search(fitting, validation, references):
    panel, validating = prepare_panel(fitting, extended=True), prepare_panel(validation, extended=True)
    target = fitting["passengers"].to_numpy() / fitting["min_high_passengers"].to_numpy()
    y = validation["actual_high"].to_numpy(dtype=bool)
    early = validation["date"].lt(pd.Timestamp(VALIDATION_CHECK_START)).to_numpy()
    early_y = y[early]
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
                        cutoff = best_f2_threshold(y, probability)
                        f2, alerts, tp, fp = alert_counts(probability, y, cutoff)
                        early_cut = best_f2_threshold(early_y, probability[early])
                        late = alert_counts(probability[~early], y[~early], early_cut)[0]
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


def main():
    _, fitting, validation, _ = prepare_alert_samples()
    for rows in (validation, validation.loc[inner_validation_mask(validation)]):
        references, _ = search_models(fitting, rows)
        best, ranking = search(fitting, rows, references)
        print(f"{len(rows)} 条验证记录，{len(ranking)} 组配置，最高 F₂ {ranking.iloc[0].f2:.4f}")
        print(best["spec"], best["alert_threshold"])
        if best["spec"] != dict(SPEC, weekday_mix=0, other_mix=0):
            raise ValueError("筛选所得配置与用于评估的配置不一致")
