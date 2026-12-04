"""拟合并筛选两个最终改进方案所用的贝叶斯与逻辑回归子模型。"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from 分类评估公共模块 import CLASSIFICATION_OUTPUT, PARAMETERS_PATH, read_frozen_parameters
from 分类改进模型 import FITTERS, SCORERS, candidate_specs, prepare_panel, time_weights
from 回归公共模块 import TRAIN_END, VALIDATION_END
from 高客流预警 import prepare_alert_samples, source_hashes
from 预警优化公共模块 import CALENDAR_PATH
from 预警评价 import measure, write_outputs

CHOICES_FILE = "融合子模型参数.json"
SEARCH_FILE = "融合子模型验证筛选.csv"
VALIDATION_CHECK_START = pd.Timestamp("2026-03-01")


def inputs_fingerprint():
    return {
        **source_hashes(),
        "原始预警基线参数": sha256(PARAMETERS_PATH.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "当前日历": sha256(CALENDAR_PATH.read_text(encoding="utf-8").encode("utf-8")).hexdigest(),
    }


def development_data(original):
    _, fitting, validation, cutoffs = prepare_alert_samples()
    saved = pd.DataFrame(original["passenger_thresholds"])
    pd.testing.assert_frame_equal(cutoffs, saved)
    if fitting["date"].max() != TRAIN_END or validation["date"].max() != VALIDATION_END:
        raise ValueError("训练或验证段与项目时间切分不一致。")
    return fitting, validation


def shared_limit(scores, limit):
    """Pick the largest number of alerts under the cap, preserving whole score ties."""
    if scores.ndim != 1 or not (np.isfinite(scores) & (scores >= 0) & (scores <= 1)).all():
        raise ValueError("每条记录须有一个有效概率。")
    if scores.size == 0 or limit <= 0:
        return None
    ordered = np.sort(scores)[::-1]
    endpoints = np.flatnonzero(np.r_[ordered[1:] != ordered[:-1], True])
    allowed = endpoints[endpoints < limit]
    return float(ordered[allowed[-1]]) if allowed.size else None


def validation_metrics(rows, scores, limit):
    threshold = shared_limit(scores, limit)
    quality = measure(rows, scores, threshold)
    early = rows["date"].lt(VALIDATION_CHECK_START).to_numpy()
    early_limit = int(early.sum()) * limit // len(rows)
    early_threshold = shared_limit(scores[early], early_limit)
    later = measure(rows.loc[~early], scores[~early], early_threshold)
    return threshold, quality, later["f2"]


def search_models(original, fitting, validation):
    training_panel, validation_panel = prepare_panel(fitting), prepare_panel(validation)
    actual = fitting["actual_high"].to_numpy(dtype=int)
    limit = original["validation_alert_limit"]
    results, selected = [], {}
    weights = {days: time_weights(fitting, days) for days in (0, 270)}
    with threadpool_limits(limits=1):
        for family in FITTERS:
            best_rank = None
            for spec in candidate_specs(family):
                estimate = FITTERS[family](training_panel, actual, weights[spec["half_life_days"]], spec)
                scores = SCORERS[family](validation_panel, spec, estimate)
                cutoff, metrics, later_f2 = validation_metrics(validation, scores, limit)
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


def select(output):
    original = read_frozen_parameters()
    inputs = inputs_fingerprint()
    fitting, validation = development_data(original)
    selected, results = search_models(original, fitting, validation)
    if inputs_fingerprint() != inputs:
        raise ValueError("选型期间输入数据发生变化。")
    payload = {
        "inputs": inputs,
        "training_end": TRAIN_END.date().isoformat(),
        "validation_end": VALIDATION_END.date().isoformat(),
        "validation_alert_limit": original["validation_alert_limit"],
        "fitting_rows": len(fitting),
        "models": selected,
    }
    write_outputs(output, {
        SEARCH_FILE: results, CHOICES_FILE: json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=CLASSIFICATION_OUTPUT)
    args = parser.parse_args()
    select(args.output_dir)


if __name__ == "__main__":
    main()
