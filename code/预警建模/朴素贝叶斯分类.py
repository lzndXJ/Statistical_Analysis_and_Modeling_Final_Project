"""Evaluate the course's categorical Naive Bayes classifier for traffic alerts."""

import numpy as np
import pandas as pd
from scipy.special import logsumexp
from sklearn.naive_bayes import CategoricalNB

from 高客流预警 import GROUP_FIELDS, GROUPS
from 回归公共模块 import HOLIDAY_FLAGS
from 预警评价 import run_single_scheme

SCHEME = "朴素贝叶斯"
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


if __name__ == "__main__":
    run_single_scheme(predict, SCHEME)
