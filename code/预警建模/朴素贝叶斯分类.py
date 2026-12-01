"""Evaluate the course's categorical Naive Bayes classifier for traffic alerts."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import logsumexp
from sklearn.naive_bayes import CategoricalNB

from 逻辑回归公共模块 import predict_from_parameters as logistic_scores
from 高客流预警 import (
    GROUP_FIELDS,
    GROUPS,
    HIGH_TRAFFIC_PERCENTILE,
    OUTPUT_DIR,
    prepare_alert_samples,
    source_hashes,
)
from 回归公共模块 import HOLIDAY_FLAGS
from 星期交互降雨逻辑回归 import SCHEME as WITH_RAIN
from 预警评价 import (
    prediction_table,
    run_scheme_for_percentile,
    run_validation,
    threshold_candidates,
    write_outputs,
)

SCHEME = "朴素贝叶斯"
WITHOUT_RAIN = "星期交互无降雨逻辑回归"
GROUP_CODES = {group: code for code, group in enumerate(GROUPS)}
HISTORY_LAGS = ("lag_2", "lag_7")
BAND_QUANTILES = (0.25, 0.50, 0.75)
CATEGORY_COUNTS = (7 * len(GROUPS), 2 ** len(HOLIDAY_FLAGS), 4, 4)
BAND_COLUMNS = pd.MultiIndex.from_product([HISTORY_LAGS, BAND_QUANTILES])


def categorical_features(rows, cutoffs):
    keys = pd.MultiIndex.from_frame(rows[GROUP_FIELDS])
    group = keys.map(GROUP_CODES).to_numpy(dtype=int)
    weekday = rows["weekday"].to_numpy(dtype=int)
    group_weekday = 7 * group + weekday - 1
    # A single category records the joint combination of the calendar flags.
    holiday = rows[HOLIDAY_FLAGS].to_numpy(dtype=int) @ (2 ** np.arange(len(HOLIDAY_FLAGS)))
    columns = [group_weekday, holiday]
    for lag in HISTORY_LAGS:
        boundaries = cutoffs[lag].reindex(keys).to_numpy(dtype=float)
        if not np.isfinite(boundaries).all():
            raise ValueError(f"Every port and direction needs training band boundaries for {lag}.")
        columns.append((rows[lag].to_numpy()[:, None] >= boundaries).sum(axis=1))
    return np.column_stack(columns)


def predict_from_parameters(rows, parameters):
    cutoffs = pd.DataFrame(
        parameters["history_bands"],
        index=pd.MultiIndex.from_tuples(GROUPS, names=GROUP_FIELDS),
        columns=BAND_COLUMNS,
    )
    features = categorical_features(rows, cutoffs)
    joint = np.zeros((len(rows), 2))
    for categories, log_prob in zip(features.T, parameters["category_log_prob"], strict=True):
        joint += np.asarray(log_prob)[:, categories].T
    joint += parameters["class_log_prior"]
    return np.exp(joint[:, 1] - logsumexp(joint, axis=1))


def predict(_training, fitting, validation):
    cutoffs = fitting.groupby(GROUP_FIELDS)[list(HISTORY_LAGS)].quantile(BAND_QUANTILES).unstack()
    classifier = CategoricalNB(alpha=1.0, min_categories=CATEGORY_COUNTS)
    classifier.fit(categorical_features(fitting, cutoffs), fitting["actual_high"].to_numpy(dtype=int))
    parameters = {
        "kind": "categorical_naive_bayes",
        "n_rows": len(fitting),
        "alpha": classifier.alpha,
        "history_bands": cutoffs.reindex(index=GROUPS, columns=BAND_COLUMNS).to_numpy().tolist(),
        "class_log_prior": classifier.class_log_prior_.tolist(),
        "category_log_prob": [values.tolist() for values in classifier.feature_log_prob_],
    }
    return predict_from_parameters(validation, parameters), parameters


def at_common_limit(scores, actual, limit):
    choices = threshold_candidates(actual, scores)
    selected = max((choice for choice in choices if choice.alerts <= limit),
                   key=lambda choice: choice.alerts)
    own_best = max(choices[1:], key=lambda choice: choice.rank)
    return {
        "提醒数": selected.alerts,
        "提醒概率门槛": selected.probability,
        "报中P80": selected.tp,
        "漏报P80": selected.fn,
        "误报低于P80": selected.fp,
        "各自选定门槛的F2": float(own_best.f2 or 0),
        "各自选定门槛的提醒数": own_best.alerts,
    }


def experiment(output):
    saved = json.loads((OUTPUT_DIR / "预警模型参数.json").read_text(encoding="utf-8"))
    hashes = source_hashes()
    if hashes != saved["input_sha256"]:
        raise ValueError("The input tables differ from the saved validation comparison.")
    limit = saved["validation_alert_limit"]
    training, fitting, validation, _ = prepare_alert_samples()
    run = run_validation(predict, SCHEME, HIGH_TRAFFIC_PERCENTILE, training, fitting, validation)
    reference = saved["definitions"][str(HIGH_TRAFFIC_PERCENTILE)]["models"]
    rain_result = reference.get(WITH_RAIN) or reference["星期交互降雨逻辑回归"]
    rain_model = rain_result["parameters"]
    methods = {
        WITHOUT_RAIN: logistic_scores(validation.assign(rain_high=np.nan), rain_model),
        WITH_RAIN: logistic_scores(validation, rain_model),
        SCHEME: run.probabilities,
    }
    actual = validation["actual_high"].to_numpy(dtype=bool)
    results = {name: at_common_limit(scores, actual, limit) for name, scores in methods.items()}
    label = f"P{HIGH_TRAFFIC_PERCENTILE}"
    metrics = [{"训练人数线": label, "分类方法": name, "提醒上限": limit, **row}
               for name, row in results.items()]
    bayes = results[SCHEME]
    matched_limit = bayes["提醒数"]
    if matched_limit < limit:
        for name in (WITHOUT_RAIN, WITH_RAIN):
            row = at_common_limit(methods[name], actual, matched_limit)
            metrics.append({"训练人数线": label, "分类方法": name, "提醒上限": matched_limit, **row})

    if source_hashes() != hashes:
        raise ValueError("The input tables changed during validation.")
    overview = pd.DataFrame(metrics)
    write_outputs(output, {
        "朴素贝叶斯验证对照.csv": overview,
        "朴素贝叶斯逐日预警.csv": prediction_table(validation, run, bayes["提醒概率门槛"]),
    })
    print(overview[["训练人数线", "分类方法", "提醒上限", "提醒数", "报中P80", "漏报P80", "误报低于P80"]]
          .to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description="在同一验证期比较朴素贝叶斯与逻辑回归")
    parser.add_argument("--percentile", type=int, choices=(HIGH_TRAFFIC_PERCENTILE,),
                        help="独立运行 P80 朴素贝叶斯")
    parser.add_argument("--output-dir", type=Path, help="保存评估结果的目录")
    args = parser.parse_args()
    if args.percentile is None:
        experiment(args.output_dir or OUTPUT_DIR / "朴素贝叶斯试验")
    else:
        run_scheme_for_percentile(predict, SCHEME, args.percentile, args.output_dir)


if __name__ == "__main__":
    main()
