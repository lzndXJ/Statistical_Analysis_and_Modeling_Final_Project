"""Share validation, threshold selection and output across the alert schemes."""

import argparse
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from 高客流预警 import HIGH_TRAFFIC_PERCENTILE, prepare_alert_samples
from 回归公共模块 import GROUPS, HIGH_PSR, KEY, ordinary_day_mask, publish_artifact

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


@dataclass(frozen=True)
class ValidationRun(AlertScores):
    parameters: dict
    candidates: tuple
    threshold: Threshold


def threshold_candidates(actual, probabilities):
    order = np.argsort(-probabilities, kind="stable")
    sorted_probabilities = probabilities[order]
    # The last index of each equal-score group is an admissible alert count.
    ends = np.flatnonzero(np.r_[sorted_probabilities[1:] != sorted_probabilities[:-1], True])
    cumulative_hits = np.cumsum(actual[order])
    positives = int(cumulative_hits[-1])

    candidates = [Threshold(None, 0, 0, positives)]
    for end in ends:
        hits = int(cumulative_hits[end])
        candidates.append(Threshold(float(sorted_probabilities[end]), hits,
                                    int(end + 1) - hits, positives - hits))
    return tuple(candidates)


def run_validation(predict, scheme, percentile, training, fitting, validation):
    probabilities, parameters = predict(training, fitting, validation)
    probabilities = np.asarray(probabilities, dtype=float)
    if (probabilities.shape != (len(validation),)
            or not np.isfinite(probabilities).all()
            or not ((0 <= probabilities) & (probabilities <= 1)).all()):
        raise ValueError(f"{scheme} must return one finite probability per validation row.")
    choices = threshold_candidates(validation["actual_high"].to_numpy(dtype=bool), probabilities)
    # F2 selection considers observed probabilities. The zero-alert candidate is
    # reserved for the comparison with a shared limit on the number of alerts.
    selected = max(choices[1:], key=lambda choice: choice.rank)
    return ValidationRun(percentile, scheme, probabilities, parameters, choices, selected)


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

    weekend = validation["is_weekend"].eq(1)
    ordinary = ordinary_day_mask(validation)
    hk_holiday = validation["hk_holiday"].eq(1)
    mainland_holiday = validation["mainland_holiday"].eq(1)
    masks = {
        "周末": weekend,
        "普通工作日": ordinary & ~weekend,
        "普通周末": ordinary & weekend,
        "香港公众假期": hk_holiday,
        "内地放假": mainland_holiday,
        "两地至少一地放假": hk_holiday | mainland_holiday,
        "两地同时放假": hk_holiday & mainland_holiday,
        "内地补班": validation["mainland_makeup_workday"].eq(1),
        "显著降雨预报中高或高": validation["forecast_psr"].isin(HIGH_PSR),
    }
    rows.extend(metric_row(validation, run, threshold, stage=stage, scope=scope, mask=mask)
                for scope, mask in masks.items())
    return rows


def prediction_table(validation, run, threshold):
    table = validation[[*KEY, "passengers", "min_high_passengers", "actual_high"]].rename(
        columns={"passengers": "actual_passengers"}
    )
    table.insert(0, "percentile", run.percentile)
    table.insert(1, "scheme", run.scheme)
    return table.assign(
        probability=run.probabilities,
        alert_threshold=threshold,
        alert=alert_flags(run.probabilities, threshold),
    )


def write_outputs(output_dir, artifacts):
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="预警结果-") as scratch:
        staging = Path(scratch)
        for name, data in artifacts.items():
            path = staging / name
            if isinstance(data, pd.DataFrame):
                data.to_csv(path, index=False, date_format="%Y-%m-%d", encoding="utf-8-sig",
                            lineterminator="\n")
            else:
                path.write_text(data, encoding="utf-8", newline="\n")
        for name in artifacts:
            publish_artifact(staging / name, output_dir)


def print_threshold(run):
    selected = run.threshold
    print(f"P{run.percentile} {run.scheme}，提醒线 {selected.probability:.8%}，"
          f"F₂ {float(selected.f2 or 0):.4f}，报对 {selected.tp}，漏报 {selected.fn}，"
          f"误报 {selected.fp}")


def run_single_scheme(predict, scheme):
    parser = argparse.ArgumentParser(description=f"在验证期评估{scheme}")
    parser.add_argument("--percentile", type=int, choices=(HIGH_TRAFFIC_PERCENTILE,),
                        default=HIGH_TRAFFIC_PERCENTILE)
    parser.add_argument("--output-dir", type=Path, help="保存逐日预测和分组指标的目录")
    args = parser.parse_args()
    run_scheme_for_percentile(predict, scheme, args.percentile, args.output_dir)


def run_scheme_for_percentile(predict, scheme, percentile, output_dir):
    training, fitting, validation, _ = prepare_alert_samples(percentile)
    run = run_validation(predict, scheme, percentile, training, fitting, validation)
    print_threshold(run)
    if output_dir is not None:
        threshold = run.threshold.probability
        stem = f"{scheme}（第八十百分位）"
        write_outputs(output_dir, {
            f"{stem}逐日预警.csv": prediction_table(validation, run, threshold),
            f"{stem}分组指标.csv": pd.DataFrame(
                grouped_metrics(validation, run, threshold, stage="各自选定门槛")
            ),
        })
