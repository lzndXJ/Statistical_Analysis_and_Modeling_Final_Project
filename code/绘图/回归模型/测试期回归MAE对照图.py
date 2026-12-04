"""绘制四个回归方案在固定测试期的平均绝对误差。"""

import argparse
import sys
from math import ceil
from pathlib import Path

from matplotlib.ticker import MultipleLocator, StrMethodFormatter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.绘图设置 import FIGURE_DIR, MODEL_STYLES, MUTED, plt, read_mae, save_png, set_style
from 回归公共模块 import ROOT, TEST_END, TEST_START


METRICS = ROOT / "docs" / "最终评估" / "回归测试指标.csv"
OUTPUT = FIGURE_DIR / "回归模型" / "测试期"
FILENAME = "测试期回归四方案MAE对照图.png"


def build_figure(metrics):
    set_style()
    figure, ax = plt.subplots(figsize=(10.5, 5.6))
    figure.subplots_adjust(left=0.115, right=0.971, top=0.797, bottom=0.113)
    values = metrics["mae"]
    positions = range(len(values))
    styles = [MODEL_STYLES[name] for name in values.index]
    bars = ax.bar(positions, values, width=0.62, color=[style.color for style in styles])
    ax.bar_label(bars, labels=[f"{value:,.2f}" for value in values], padding=6,
                 fontsize=11, fontweight="bold")
    ax.set_xticks(positions, labels=[style.label for style in styles])
    ax.set_ylim(0, ceil(values.max() * 1.14 / 2_000) * 2_000)
    ax.set_ylabel("平均绝对误差（人次）", labelpad=12)
    ax.yaxis.set_major_locator(MultipleLocator(2_000))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="y")
    ax.tick_params(axis="both", pad=7)

    rows = int(metrics["n_rows"].iloc[0])
    figure.text(0.115, 0.931, "四种回归方案的固定测试期误差", fontsize=20, fontweight="bold")
    figure.text(0.115, 0.872, f"{TEST_START:%Y-%m-%d} 至 {TEST_END:%Y-%m-%d} · {rows:,} 条测试记录",
                fontsize=11, color=MUTED)
    return figure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, default=METRICS, help="回归测试指标表")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT, help="PNG 输出目录")
    args = parser.parse_args()
    metrics = read_mae(["overall"], metrics_path=args.metrics).loc["overall"]
    save_png(build_figure(metrics), FILENAME, output_dir=args.output_dir)


if __name__ == "__main__":
    main()
