"""Plot the overall validation MAE of the four regression schemes."""

import sys
from datetime import timedelta
from math import ceil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.绘图设置 import MODEL_STYLES, MUTED, read_mae, save_png, set_style
from matplotlib import pyplot as plt
from matplotlib.ticker import MultipleLocator, StrMethodFormatter

from 回归公共模块 import TRAIN_END, VALIDATION_END


OUTPUT_NAME = "四方案整体误差柱状图.png"


def build_figure():
    set_style()
    metrics = read_mae(["overall"]).loc["overall"]
    values = metrics["mae"]
    labels = [style.label for style in MODEL_STYLES.values()]

    figure, ax = plt.subplots(figsize=(10.5, 5.6))
    figure.subplots_adjust(left=0.115, right=0.971, top=0.797, bottom=0.113)
    bars = ax.bar(range(len(values)), values, width=0.62,
                  color=[style.color for style in MODEL_STYLES.values()])
    ax.bar_label(bars, labels=[f"{value:,.0f}" for value in values], padding=6,
                 fontsize=11, fontweight="bold")
    ax.set_xticks(range(len(values)), labels=labels)
    ax.set_ylim(0, ceil(values.max() * 1.14 / 2_000) * 2_000)
    ax.set_ylabel("平均绝对误差（人次）", labelpad=12)
    ax.yaxis.set_major_locator(MultipleLocator(2_000))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="y")
    ax.tick_params(axis="both", pad=7)

    first_day = TRAIN_END + timedelta(days=1)
    count = int(metrics["n_rows"].iloc[0])
    figure.text(0.115, 0.931, "四种回归方案的整体验证误差", fontsize=20, fontweight="bold")
    figure.text(0.115, 0.872, f"{first_day:%Y-%m-%d} 至 {VALIDATION_END:%Y-%m-%d} · {count:,} 条验证记录",
                fontsize=11, color=MUTED)
    return figure


if __name__ == "__main__":
    save_png(build_figure(), OUTPUT_NAME)
