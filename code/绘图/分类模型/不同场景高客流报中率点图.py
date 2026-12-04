"""绘制当前四个预警方案在不同验证场景下的高客流报中率。"""

import sys
from pathlib import Path

import numpy as np
from matplotlib.ticker import PercentFormatter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.绘图设置 import plt, save_png, set_style
from 公共.预警绘图设置 import COLORS, MARKERS, NAMES, read_validation_alerts, validation_parser
from 回归公共模块 import ordinary_day_mask
from 预警优化公共模块 import holiday_calendar


def build_figure(rows, alerts, *, period="验证期"):
    ordinary = ordinary_day_mask(rows)
    weekend = rows["is_weekend"].eq(1)
    calendar = holiday_calendar().reindex(rows["date"])
    eve = calendar["holiday_eve"].to_numpy(dtype=bool)
    actual = rows["actual_high"].to_numpy()
    cases = (
        ("普通工作日", ordinary & ~weekend),
        ("普通周末", ordinary & weekend),
        ("假期当天", rows[["hk_holiday", "mainland_holiday"]].eq(1).any(axis=1)),
        ("假期前一天出境", eve & rows["direction"].eq("departure")),
    )
    figure, axes = plt.subplots(2, 2, figsize=(12, 7.2), sharex=True, sharey=True)
    figure.subplots_adjust(left=0.22, right=0.94, top=0.82, bottom=0.15, wspace=0.24, hspace=0.49)
    figure.suptitle(f"{period}各场景的高客流报中率", x=0.05, y=0.96, ha="left", fontsize=18, weight="bold")
    for ax, (name, mask) in zip(axes.flat, cases, strict=True):
        targets = actual & np.asarray(mask, dtype=bool)
        positives = int(targets.sum())
        if not positives:
            raise ValueError(f"{name}需要至少一条实际高客流记录。")
        hits = alerts[:, targets].sum(axis=1)
        ax.set_title(f"{name} · 实际高客流 {positives} 条", loc="left", fontsize=12, pad=9)
        for i, (count, color, marker) in enumerate(zip(hits, COLORS, MARKERS, strict=True)):
            rate = count / positives
            ax.scatter(rate, i, color=color, marker=marker, s=50, zorder=3, clip_on=False)
            shift = 8 if rate < 0.23 else -8
            ax.annotate(f"{count} 条", (rate, i), xytext=(shift, 0), textcoords="offset points",
                        ha="left" if shift > 0 else "right", va="center", fontsize=10)
        ax.set_xlim(0, 1)
        ax.set_ylim(3.5, -0.5)
        ax.set_xticks(np.linspace(0, 1, 5))
        ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.set_yticks(np.arange(len(NAMES)), NAMES)
        ax.tick_params(axis="x", labelbottom=True)
        ax.spines["left"].set_visible(False)
        ax.grid(axis="x")
    figure.supxlabel("报中数／实际高客流数", x=0.58, y=0.065, fontsize=11)
    figure.text(0.05, 0.027, "普通日排除两地假期与内地补班。假期前一天为两地任一放假区间开始前的一天。",
                fontsize=9.7)
    return figure


def main():
    args = validation_parser(__doc__).parse_args()
    set_style()
    validation, alerts = read_validation_alerts(args.evaluation_dir)
    save_png(build_figure(validation, alerts), "验证期不同场景高客流报中率点图.png", output_dir=args.output_dir)


if __name__ == "__main__":
    main()
