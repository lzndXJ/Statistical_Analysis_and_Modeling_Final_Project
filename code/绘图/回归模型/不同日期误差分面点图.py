"""Plot validation MAE in matching date groups for the four regression schemes."""

import sys
from math import ceil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.绘图设置 import MODEL_STYLES, MUTED, read_mae, save_png, set_style
from matplotlib import pyplot as plt
from matplotlib.ticker import MultipleLocator, StrMethodFormatter


DATE_GROUPS = {
    "ordinary_weekday": "普通工作日",
    "ordinary_weekend": "普通周末",
    "either_holiday": "两地任一放假",
    "psr_medium_high_or_high": "显著降雨预报为中高或高",
}
OUTPUT_NAME = "四方案分日期误差点图.png"


def build_figure(metrics=None, *, title="不同日期的预测误差"):
    set_style()
    if metrics is None:
        metrics = read_mae(DATE_GROUPS)
    limit = ceil(metrics["mae"].max() * 1.19 / 5_000) * 5_000
    positions = range(len(MODEL_STYLES))
    labels = [style.label for style in MODEL_STYLES.values()]

    figure, axes = plt.subplots(2, 2, figsize=(12.0, 7.1), sharex=True, sharey=True)
    figure.subplots_adjust(left=0.191, right=0.976, top=0.803, bottom=0.134,
                           wspace=0.13, hspace=0.37)
    for ax, (scope, group_label) in zip(axes.flat, DATE_GROUPS.items(), strict=True):
        group = metrics.loc[scope]
        days, rows = group[["n_days", "n_rows"]].iloc[0].astype(int)
        best = group["mae"].idxmin()
        ax.set_title(f"{group_label}（{days} 天，{rows:,} 条）", loc="left",
                     fontsize=12.5, fontweight="bold", pad=12)
        for position, (model, style) in enumerate(MODEL_STYLES.items()):
            value = group.at[model, "mae"]
            ax.scatter(value, position, s=59, marker=style.marker, color=style.color, zorder=3)
            ax.annotate(f"{value:,.0f}", (value, position), xytext=(7, 0),
                        textcoords="offset points", va="center", fontsize=10.5,
                        fontweight="bold" if model == best else "normal")
        ax.set_yticks(positions, labels=labels)
        ax.grid(axis="x")
        ax.tick_params(axis="y", pad=8, labelsize=10.5)
        ax.tick_params(axis="x", pad=6, labelsize=10)

    ax = axes[0, 0]
    ax.set_xlim(0, limit)
    ax.set_ylim(len(MODEL_STYLES) - 0.45, -0.55)
    ax.xaxis.set_major_locator(MultipleLocator(5_000))
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    figure.supxlabel("平均绝对误差（人次）", x=0.582, y=0.060, fontsize=11.5)
    figure.text(0.191, 0.931, title, fontsize=20, fontweight="bold")
    figure.text(0.191, 0.875, "四组使用相同横轴刻度。每组最小误差用粗体标出。",
                fontsize=11, color=MUTED)
    return figure


if __name__ == "__main__":
    save_png(build_figure(), OUTPUT_NAME)
