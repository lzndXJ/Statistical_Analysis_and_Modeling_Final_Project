"""绘制当前四个预警方案在验证期判对的记录数。"""

import sys
from pathlib import Path

import numpy as np
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.绘图设置 import INK, MUTED, plt, save_png, set_style
from 公共.预警绘图设置 import NAMES, read_validation_alerts, validation_parser


def build_figure(validation, alerts):
    actual = validation["actual_high"].to_numpy()
    hits = (alerts & actual).sum(axis=1)
    correct_quiet = (~alerts & ~actual).sum(axis=1)
    total, high = len(actual), int(actual.sum())
    positions = np.arange(len(NAMES))
    figure, ax = plt.subplots(figsize=(11.6, 4.7))
    figure.subplots_adjust(left=0.23, right=0.96, top=0.72, bottom=0.18)
    figure.suptitle("验证期四种预警方案判对的记录数", x=0.05, y=0.96, ha="left", fontsize=18, weight="bold")
    figure.text(0.05, 0.84, f"{total:,} 条记录，其中实际高客流 {high} 条，普通客流 {total-high:,} 条。",
                color=MUTED)
    hit_bars = ax.barh(positions, hits, height=0.57, color="#0072B2", label="报中高客流")
    quiet_bars = ax.barh(positions, correct_quiet, left=hits, height=0.57, color="#BDCDDB",
                         label="普通客流正确未预警")
    ax.bar_label(hit_bars, labels=[f"{n:,}" for n in hits], label_type="center", color="white", weight="bold")
    ax.bar_label(quiet_bars, labels=[f"{n:,}" for n in correct_quiet], label_type="center", color=INK)
    ax.bar_label(quiet_bars, labels=[f"{n:,}" for n in hits+correct_quiet], padding=5, color=INK, weight="bold")
    ax.set_yticks(positions, NAMES)
    ax.invert_yaxis()
    ax.set_xlim(0, total)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.set_xlabel("判对的记录数（条）")
    ax.grid(axis="x")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.02), frameon=False, ncols=2)
    figure.text(0.05, 0.045, "实际高客流按各组训练期 P80 判定。预警采用各方案在 540 条上限内锁定的概率门槛。",
                fontsize=10)
    return figure


def main():
    args = validation_parser(__doc__).parse_args()
    set_style()
    validation, alerts = read_validation_alerts(args.evaluation_dir)
    save_png(build_figure(validation, alerts), "验证期四方案预警正确判定对照图.png", output_dir=args.output_dir)


if __name__ == "__main__":
    main()
