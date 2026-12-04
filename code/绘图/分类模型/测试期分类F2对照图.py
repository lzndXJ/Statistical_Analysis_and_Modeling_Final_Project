"""绘制四个预警方案在固定测试期的 F₂、误报和漏报。"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.ticker import MaxNLocator

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.绘图设置 import FIGURE_DIR, MUTED, plt, save_png, set_style
from 公共.预警绘图设置 import COLORS, LABELS, MARKERS, SCHEMES, evaluation_parser, group_rows
from 回归公共模块 import TEST_END, TEST_START


OUTPUT = FIGURE_DIR / "分类模型" / "测试期"
FILENAME = "测试期分类四方案F2对照图.png"


def build_figure(metrics):
    rows = group_rows(metrics, "测试期", "全部记录").loc[list(SCHEMES)]
    scores = rows["f2"].to_numpy()
    errors = rows[["fp", "fn"]]
    if not rows["f2"].between(0, 1).all() or not errors.ge(0).all().all():
        raise ValueError("各方案须有有效的 F₂、误报和漏报数。")

    set_style()
    figure, (score_ax, error_ax) = plt.subplots(1, 2, figsize=(12.2, 4.9), sharey=True)
    figure.subplots_adjust(left=0.205, right=0.96, bottom=0.21, top=0.73, wspace=0.25)
    figure.suptitle("四种高客流预警方案的固定测试期表现", x=0.05, y=0.96,
                    ha="left", fontsize=18, weight="bold")
    total, positives = int(rows["n_rows"].iloc[0]), int(rows["n_actual_high"].iloc[0])
    figure.text(0.05, 0.865, f"{TEST_START:%Y-%m-%d} 至 {TEST_END:%Y-%m-%d} · "
                f"{total:,} 条记录 · {positives} 条实际高客流", fontsize=11, color=MUTED)

    positions = np.arange(len(rows))
    for i, (value, color, marker) in enumerate(zip(scores, COLORS, MARKERS, strict=True)):
        score_ax.scatter(value, i, color=color, marker=marker, s=64, zorder=3)
        offset = 9 if value <= 0.88 else -9
        score_ax.annotate(f"{value:.4f}", (value, i), xytext=(offset, 0), textcoords="offset points",
                          ha="left" if offset > 0 else "right", va="center",
                          weight="bold" if value == scores.max() else "normal")
    score_ax.set_yticks(positions, [LABELS.get(name, name) for name in rows.index])
    score_ax.set_ylim(len(rows) - 0.5, -0.5)
    score_ax.set_xlim(0, 1)
    score_ax.set_xticks(np.linspace(0, 1, 5))
    score_ax.set_title("预警得分", loc="left", fontsize=13, pad=9)
    score_ax.set_xlabel(r"$F_2$")
    score_ax.grid(axis="x")

    for field, offset, color, hatch, label in (
        ("fp", -0.17, "#4D779D", "", "误报"),
        ("fn", 0.17, "#D88A3C", "///", "漏报"),
    ):
        bars = error_ax.barh(positions + offset, errors[field], height=0.27, color=color,
                             hatch=hatch, edgecolor="#304257", linewidth=0.45, label=label)
        error_ax.bar_label(bars, padding=4, fontsize=10)
    error_ax.set_xlim(0, max(1, 1.19 * errors.to_numpy().max()))
    error_ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    error_ax.set_xlabel("记录数（条）")
    error_ax.grid(axis="x")
    error_ax.legend(loc="lower left", bbox_to_anchor=(0, 1.02), frameon=False, ncol=2)
    figure.text(0.05, 0.06, "各方案逐条应用验证期锁定的概率门槛。", fontsize=10, color=MUTED)
    return figure


def main():
    args = evaluation_parser(__doc__, OUTPUT).parse_args()
    save_png(build_figure(pd.read_csv(args.metrics)), FILENAME, output_dir=args.output_dir)


if __name__ == "__main__":
    main()
