"""读取当前四个方案的验证预测和评估指标，统一绘图口径。"""

import argparse
import sys
from pathlib import Path

import numpy as np

from .绘图设置 import FIGURE_DIR

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "最终评估"))
from 分类四方案最终对照 import METRICS_FILE, OUTPUT, SCHEMES, validation_predictions
from 预警评价 import alert_flags


VALIDATION_FIGURE_DIR = FIGURE_DIR / "分类模型" / "验证期"
LABELS = {"朴素贝叶斯": "原始朴素贝叶斯", "逻辑回归": "原始逻辑回归"}
NAMES = [LABELS.get(scheme, scheme) for scheme in SCHEMES]
COLORS = ("#0072B2", "#915399", "#BD6500", "#007B5C")
MARKERS = ("o", "D", "^", "s")


def validation_parser(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--evaluation-dir", type=Path, default=OUTPUT, help="锁定参数所在目录")
    parser.add_argument("--output-dir", type=Path, default=VALIDATION_FIGURE_DIR, help="PNG 输出目录")
    return parser


def evaluation_parser(description, output_dir):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--metrics", type=Path, default=OUTPUT / METRICS_FILE, help="四方案分组指标表")
    parser.add_argument("--output-dir", type=Path, default=output_dir, help="PNG 输出目录")
    return parser


def alert_matrix(predictions):
    if tuple(run.scheme for run, _ in predictions) != SCHEMES:
        raise ValueError("预警预测顺序必须与最终四方案一致。")
    return np.stack([alert_flags(run.probabilities, cutoff) for run, cutoff in predictions])


def read_validation_alerts(evaluation_dir):
    validation, predictions = validation_predictions(evaluation_dir)
    return validation, alert_matrix(predictions)


def scheme_order(metrics):
    names = list(metrics["scheme"].drop_duplicates())
    if len(names) != len(COLORS):
        raise ValueError("指标表须包含四种预警方案。")
    return names


def group_rows(metrics, period, scope):
    selected = metrics.loc[metrics["period"].eq(period) & metrics["scope"].eq(scope)]
    rows = selected.set_index("scheme", verify_integrity=True).reindex(scheme_order(metrics))
    counts = rows[["n_rows", "n_actual_high"]]
    if counts.isna().to_numpy().any() or counts.nunique().ne(1).any():
        raise ValueError(f"{period} {scope}需要四个方案的相同评价样本。")
    return rows
