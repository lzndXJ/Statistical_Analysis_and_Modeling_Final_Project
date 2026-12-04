"""Shared plot styling, regression metrics and PNG publishing."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
from matplotlib import pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "回归建模"))

from 回归公共模块 import COMPARISON_DIR, FIGURE_DIR, publish_artifact


REGRESSION_FIGURE_DIR = FIGURE_DIR / "回归模型" / "验证期"


class ModelStyle(NamedTuple):
    label: str
    color: str
    marker: str
    linestyle: str


MODEL_STYLES = {
    "linear_history": ModelStyle("历史客流回归", "#0072B2", "^", ":"),
    "linear_holiday": ModelStyle("加入节假日", "#B85E00", "v", "-."),
    "linear_rain": ModelStyle("加入降雨预报", "#8B519A", "D", "--"),
    "linear_weekday_rain": ModelStyle("加入星期交互", "#007B5C", "P", "-"),
}
INK = "#172536"
MUTED = "#465669"


def set_style():
    plt.rcParams.update({
        "font.sans-serif": ["Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "DejaVu Sans"],
        "font.size": 11,
        "axes.unicode_minus": False,
        "axes.labelcolor": INK,
        "axes.edgecolor": "#CDD6E0",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "grid.color": "#E3EAF1",
        "grid.linewidth": 0.8,
        "text.color": INK,
        "figure.facecolor": "white",
    })


def read_mae(scopes, *, metrics_path=COMPARISON_DIR / "validation_metrics.csv"):
    metrics = pd.read_csv(metrics_path)
    selected = metrics.loc[metrics["scope"].isin(scopes)]
    indexed = selected.set_index(["scope", "model"], verify_integrity=True)
    keys = pd.MultiIndex.from_product([scopes, MODEL_STYLES], names=indexed.index.names)
    rows = indexed.reindex(keys)[["mae", "n_days", "n_rows"]]
    counts = rows[["n_days", "n_rows"]]
    if not np.isfinite(rows.to_numpy()).all() or rows["mae"].lt(0).any():
        raise ValueError("Expected finite nonnegative MAE for every scheme and date group.")
    if counts.le(0).any().any() or not counts.groupby(level="scope").nunique().eq(1).all().all():
        raise ValueError("Each scheme must use the same nonempty sample within a date group.")
    return rows


def save_png(figure, filename, *, output_dir=REGRESSION_FIGURE_DIR):
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output_dir) as staging:
            path = Path(staging) / filename
            figure.savefig(path, dpi=300)
            publish_artifact(path, output_dir)
    finally:
        plt.close(figure)
    print(f"已保存 {output_dir / filename}")
