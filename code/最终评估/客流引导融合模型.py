"""拟合客流与分类的融合模型，在验证期锁定配置和概率门槛。"""

import argparse
import json
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit, logit, ndtr
from sklearn.linear_model import Ridge
from threadpoolctl import threadpool_limits

from 分类评估公共模块 import CLASSIFICATION_OUTPUT, read_frozen_parameters
from 融合子模型训练 import (
    CHOICES_FILE as SUBMODEL_PARAMETERS_FILE, VALIDATION_CHECK_START,
    development_data, inputs_fingerprint, shared_limit,
)
from 分类改进模型 import HISTORY_SETS, SCORERS, logistic_design, prepare_panel, time_weights
from 回归公共模块 import TRAIN_END, VALIDATION_END
from 预警评价 import alert_flags, write_outputs

GUIDED = "客流引导融合"
CHOICES_FILE = "客流引导融合参数.json"
SEARCH_FILE = "客流引导验证筛选.csv"


def training_estimate(matrix, target, weight, panel, penalty):
    center = matrix.mean(axis=0)
    scale = np.maximum(matrix.std(axis=0), 0.025)
    normalized = (matrix - center) / scale
    model = Ridge(alpha=penalty, solver="cholesky").fit(normalized, target, sample_weight=weight)
    errors = target - model.predict(normalized)
    return {
        "center": center.tolist(), "scale": scale.tolist(),
        "intercept": float(model.intercept_), "coefficients": model.coef_.tolist(),
        "residual_scale": {
            "global": max(float(errors.std()), 0.02),
            "group": [max(float(errors[panel["group"] == code].std()), 0.02) for code in range(6)],
            "kind": [max(float(errors[panel["kind"] == code].std()), 0.02) for code in range(4)],
        },
    }


def demand_fit(panel, target, weights, spec):
    base = logistic_design(panel, spec)
    return {
        "with_rain": training_estimate(np.column_stack([base, panel["rain"]]), target, weights,
                                       panel, spec["penalty"]),
        "without_rain": training_estimate(base, target, weights, panel, spec["penalty"]),
    }


def demand_scores(panel, spec, estimates):
    base = logistic_design(panel, spec)
    rain = panel["rain"]
    available = np.isfinite(rain)
    output = np.empty(len(rain))
    scale_by = spec["scale_by"]
    for key, mask, matrix in [
        ("with_rain", available, np.column_stack([base[available], rain[available]])),
        ("without_rain", ~available, base[~available]),
    ]:
        estimate = estimates[key]
        level = (matrix - estimate["center"]) / estimate["scale"]
        level = level @ estimate["coefficients"] + estimate["intercept"]
        sigma = estimate["residual_scale"][scale_by]
        if scale_by != "global":
            sigma = np.asarray(sigma)[panel[scale_by][mask]]
        output[mask] = ndtr((level - 1) / sigma)
    return output


def blend(demand, evidence, weight, method):
    if weight == 0:
        return demand
    if method == "概率平均":
        return (1 - weight) * demand + weight * evidence
    bounds = (1e-7, 1 - 1e-7)
    return expit((1 - weight) * logit(np.clip(demand, *bounds)) + weight * logit(np.clip(evidence, *bounds)))


def locked_references():
    path = CLASSIFICATION_OUTPUT / SUBMODEL_PARAMETERS_FILE
    payload = path.read_bytes()
    references = json.loads(payload)
    if references["inputs"] != inputs_fingerprint():
        raise ValueError("融合子模型参数对应的输入数据版本不一致。")
    return references["models"], sha256(payload.replace(b"\r\n", b"\n")).hexdigest()


def alert_counts(scores, actual, threshold):
    flags = alert_flags(scores, threshold)
    tp = int((flags & actual).sum())
    alerts = int(flags.sum())
    f2 = 5 * tp / (4 * int(actual.sum()) + alerts)
    return f2, alerts, tp, alerts - tp


def search(fitting, validation, references, limit):
    train_panel = prepare_panel(fitting)
    validation_panel = prepare_panel(validation)
    target = fitting["passengers"].to_numpy() / fitting["min_high_passengers"].to_numpy()
    actual = validation["actual_high"].to_numpy(dtype=bool)
    early = validation["date"].lt(VALIDATION_CHECK_START).to_numpy()
    early_limit = int(early.sum()) * limit // len(validation)
    odds = {name: SCORERS[name](validation_panel, value["spec"], value["estimate"])
            for name, value in references.items()}
    blends = [("", 0, "客流单项")]
    blends.extend(product(odds, (0.15, 0.30, 0.45, 0.60, 0.75, 0.90), ("概率平均", "对数胜算平均")))
    weight_cache = {days: time_weights(fitting, days) for days in (0, 120, 270)}
    rows, selected, best_rank = [], None, None
    with threadpool_limits(limits=1):
        for history, terms, age, penalty in product(
            HISTORY_SETS, ("相加", "口岸星期交互", "日期类型与客流交互"),
            weight_cache, (0.3, 3.0, 15.0, 60.0),
        ):
            regression = {"history": history, "terms": terms, "half_life_days": age, "penalty": penalty}
            estimate = demand_fit(train_panel, target, weight_cache[age], regression)
            for scale_by in ("global", "group", "kind"):
                spec = {**regression, "scale_by": scale_by}
                demand = demand_scores(validation_panel, spec, estimate)
                for source, weight, method in blends:
                    probabilities = blend(demand, odds.get(source), weight, method)
                    threshold = shared_limit(probabilities, limit)
                    f2, alerts, tp, fp = alert_counts(probabilities, actual, threshold)
                    early_cut = shared_limit(probabilities[early], early_limit)
                    later_f2 = alert_counts(probabilities[~early], actual[~early], early_cut)[0]
                    blend_spec = {"source": source, "weight": weight, "method": method}
                    rows.append({
                        **spec, **blend_spec, "alert_threshold": threshold,
                        "f2": f2, "n_alerts": alerts, "tp": tp, "fp": fp,
                        "late_validation_f2": later_f2,
                    })
                    rank = (f2, later_f2, -fp)
                    if best_rank is None or rank > best_rank:
                        best_rank = rank
                        selected = {"spec": spec, "demand": estimate, "blend": blend_spec,
                                    "alert_threshold": threshold}
    return selected, pd.DataFrame(rows)


def select(output):
    original = read_frozen_parameters()
    references, fingerprint = locked_references()
    inputs = inputs_fingerprint()
    fitting, validation = development_data(original)
    limit = original["validation_alert_limit"]
    winner, candidates = search(fitting, validation, references, limit)
    if inputs != inputs_fingerprint() or fingerprint != locked_references()[1]:
        raise ValueError("选型期间输入发生变化。")
    report = {
        "training_end": TRAIN_END.date().isoformat(),
        "validation_end": VALIDATION_END.date().isoformat(),
        "inputs": inputs, "initial_parameters_sha256": fingerprint, "validation_alert_limit": limit,
        "model": winner,
    }
    best = candidates.sort_values(["f2", "late_validation_f2", "fp"], ascending=[False, False, True]).iloc[0]
    print(f"验证期比较 {len(candidates):,} 组配置。整体 F₂ {best.f2:.6f}，预警 {int(best.n_alerts)} 条。")
    print(winner["spec"], winner["blend"], repr(winner["alert_threshold"]))
    write_outputs(output, {
        CHOICES_FILE: json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        SEARCH_FILE: candidates,
    })


def score_guided(panel, initial, choice):
    demand = demand_scores(panel, choice["spec"], choice["demand"])
    parameters = choice["blend"]
    source = parameters["source"]
    evidence = None
    if source:
        reference = initial[source]
        evidence = SCORERS[source](panel, reference["spec"], reference["estimate"])
    return blend(demand, evidence, parameters["weight"], parameters["method"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=CLASSIFICATION_OUTPUT)
    args = parser.parse_args()
    select(args.output_dir)


if __name__ == "__main__":
    main()
