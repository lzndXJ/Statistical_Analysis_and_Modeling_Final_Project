"""Share validation, threshold selection and output across the alert schemes."""

from dataclasses import dataclass
from fractions import Fraction

import numpy as np
from sklearn.metrics import roc_auc_score

from 公共模块.数据与特征 import scenario_masks
from 公共模块.项目配置 import GROUPS, SCENARIO_LABELS


@dataclass(frozen=True)
class Threshold:
    probability: float | None
    tp: int
    fp: int
    fn: int

    @property
    def alerts(self):
        return self.tp + self.fp

    @property
    def f2(self):
        numerator = 5 * self.tp
        denominator = numerator + 4 * self.fn + self.fp
        return Fraction(numerator, denominator) if denominator else None

    @property
    def rank(self):
        return self.f2 or Fraction(0), -self.fn, -self.fp


@dataclass(frozen=True)
class AlertScores:
    percentile: int
    scheme: str
    probabilities: np.ndarray

THRESHOLD_RULE = "validation_max_f2"


def _threshold_counts(actual, probabilities):
    actual = np.asarray(actual)
    probabilities = np.asarray(probabilities, dtype=float)
    if actual.ndim != 1 or not actual.size or actual.shape != probabilities.shape:
        raise ValueError("预警分数与标签须为等长非空向量")
    if not np.isin(actual, [0, 1]).all() or not np.all((0 <= probabilities) & (probabilities <= 1)):
        raise ValueError("需要二元标签和 0 到 1 之间的有限概率")
    order = np.argsort(-probabilities, kind="stable")
    sorted_probabilities = probabilities[order]
    # The last index of each equal-score group is an admissible alert count.
    ends = np.flatnonzero(np.r_[sorted_probabilities[1:] != sorted_probabilities[:-1], True])
    hits = np.cumsum(actual[order], dtype=np.int64)[ends]
    return sorted_probabilities[ends], ends + 1, hits


def best_f2_threshold(actual, probabilities):
    """同分记录共同判定。先最大化 F₂，再优先少漏报、少误报。"""
    thresholds, alerts, hits = _threshold_counts(actual, probabilities)
    scores = 5 * hits / (4 * hits[-1] + alerts)
    # 按预警数递增排列，同样的命中数取第一项即误报最少。
    ties = np.flatnonzero(scores == scores.max())
    return float(thresholds[ties[hits[ties].argmax()]])


def alert_flags(probabilities, threshold):
    if threshold is None:
        return np.zeros(len(probabilities), dtype=bool)
    return probabilities >= threshold


def measure(rows, probabilities, threshold):
    actual = rows["actual_high"].to_numpy(dtype=bool)
    alerts = alert_flags(probabilities, threshold)
    tp = int((actual & alerts).sum())
    fp = int((~actual & alerts).sum())
    fn = int((actual & ~alerts).sum())
    counts = Threshold(threshold, tp, fp, fn)
    return {
        "n_days": rows["date"].nunique(),
        "n_rows": len(rows),
        "n_actual_high": tp + fn,
        "n_alerts": counts.alerts,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": len(rows) - tp - fp - fn,
        "recall": tp / (tp + fn) if tp + fn else None,
        "precision": tp / counts.alerts if counts.alerts else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
        "f2": float(counts.f2) if counts.f2 is not None else None,
        "roc_auc": roc_auc_score(actual, probabilities) if 0 < tp + fn < len(rows) else None,
    }


def metric_row(validation, run, threshold, *, stage, scope="全部记录", point="", direction="",
               mask=None):
    rows = validation
    probabilities = run.probabilities
    if mask is not None:
        rows = rows.loc[mask]
        probabilities = probabilities[np.asarray(mask, dtype=bool)]
    return {
        "percentile": run.percentile,
        "scheme": run.scheme,
        "threshold_stage": stage,
        "alert_threshold": threshold,
        "scope": scope,
        "control_point": point,
        "direction": direction,
        **measure(rows, probabilities, threshold),
    }


def grouped_metrics(validation, run, threshold, *, stage):
    rows = [metric_row(validation, run, threshold, stage=stage)]
    for point, direction in GROUPS:
        mask = validation["control_point"].eq(point) & validation["direction"].eq(direction)
        rows.append(metric_row(validation, run, threshold, stage=stage, scope="口岸方向",
                               point=point, direction=direction, mask=mask))

    masks = scenario_masks(validation)
    rows.extend(metric_row(validation, run, threshold, stage=stage, scope=label, mask=masks[key])
                for key, label in SCENARIO_LABELS.items())
    return rows
