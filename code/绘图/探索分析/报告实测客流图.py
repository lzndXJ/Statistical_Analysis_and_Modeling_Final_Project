"""Draw the report's observed traffic trends and calendar comparisons."""

import argparse
import sys
from pathlib import Path

import matplotlib.dates as mdates
import numpy as np

PLOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLOT_DIR))
sys.path.insert(0, str(PLOT_DIR.parent / "探索分析"))

from explore_traffic import calendar_views, read_full_traffic, read_traffic
from 公共.绘图设置 import MUTED, plt, save_png, set_style
from 回归公共模块 import GROUPS
from 探索分析.绘制变量关系图 import DIRECTION_NAMES, OUTPUT_DIR, PORT_NAMES, header, prepare_relationship_samples


PANEL_GROUPS = (*GROUPS[::2], *GROUPS[1::2])
ARRIVAL_COLOR = "#006BA1"
DEPARTURE_COLOR = "#B35C14"


def six_panel_figure(title, subtitle):
    figure, axes = plt.subplots(2, 3, figsize=(11.1, 6.4), sharex=True, sharey=True)
    figure.subplots_adjust(left=0.105, right=0.975, bottom=0.115, top=0.765, wspace=0.17, hspace=0.34)
    header(figure, title, subtitle)
    figure.supylabel("实测客流（万人次）", x=0.042, y=0.46, fontsize=11)
    for ax, (port, direction) in zip(axes.flat, PANEL_GROUPS, strict=True):
        ax.set_title(f"{PORT_NAMES[port]}{DIRECTION_NAMES[direction]}", loc="left", fontsize=12)
        ax.grid(axis="y")
    return figure, axes


def plot_trends(traffic):
    figure, axes = six_panel_figure(
        "三个口岸六个方向的逐日实测客流",
        "全期官方客流 · 散点为逐日观测，实线为过去 28 天移动平均（含当日）",
    )
    for ax, key in zip(axes.flat, PANEL_GROUPS, strict=True):
        rows = traffic.loc[traffic["control_point"].eq(key[0]) & traffic["direction"].eq(key[1])]
        people = rows["passengers"] / 10000
        ax.scatter(rows["date"], people, s=3.5, color="#4F83A5", alpha=0.42, edgecolors="none")
        ax.plot(rows["date"], people.rolling(28).mean(), color=ARRIVAL_COLOR, linewidth=1.45)
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%y/%m"))
        ax.set_ylim(bottom=0)
    return figure


def plot_holidays(traffic, daily):
    names = ("ordinary_weekday", "ordinary_weekend", "hk_holiday", "mainland_holiday", "mainland_makeup_workday")
    labels = ("工作日", "周末", "香港假期", "内地假期", "内地补班")
    views = calendar_views(daily)
    subtitle = "工作日和周末均为普通日 · " + "  /  ".join(
        f"{label} {views[name].sum()} 天" for name, label in zip(names, labels, strict=True)
    )
    figure, axes = six_panel_figure("日期类别与实际客流分布", subtitle)
    figure.subplots_adjust(bottom=0.13)
    for ax, (port, direction) in zip(axes.flat, PANEL_GROUPS, strict=True):
        rows = traffic.loc[traffic["control_point"].eq(port) & traffic["direction"].eq(direction)]
        data = [rows.loc[rows["date"].isin(daily.index[views[name]]), "passengers"] / 10000 for name in names]
        boxes = ax.boxplot(
            data, tick_labels=labels, patch_artist=True,
            medianprops={"color": ARRIVAL_COLOR, "linewidth": 1.6},
            flierprops={"markersize": 2.1, "alpha": 0.42, "markeredgecolor": MUTED},
        )
        for box, color in zip(boxes["boxes"], ("#E3EDF3", "#9FC5DA", "#C9DBCB", "#E5D4AF", "#D8D0E1"), strict=True):
            box.set_facecolor(color)
            box.set_edgecolor(MUTED)
        ax.tick_params(axis="x", labelsize=8.5)
        ax.set_ylim(bottom=0)
    return figure


def plot_weekday_interaction(training):
    ordinary = training.loc[~training["hk_holiday"].eq(1) & ~training["mainland_holiday"].eq(1)
                            & ~training["mainland_makeup_workday"].eq(1)].copy()
    ordinary["weekday"] = ordinary["date"].dt.dayofweek
    summary = ordinary.groupby(["control_point", "direction", "weekday"])["passengers"].agg(
        median="median", lower=lambda x: x.quantile(0.25), upper=lambda x: x.quantile(0.75), n="size",
    )
    if len(summary) != 42:
        raise ValueError("Expected an ordinary-day sample for each of six directions and seven weekdays.")
    figure, axes = plt.subplots(1, 3, figsize=(11.1, 4.8), sharex=True, sharey=True)
    figure.subplots_adjust(left=0.105, right=0.975, bottom=0.175, top=0.70, wspace=0.17)
    header(
        figure, "同一星期在入境和出境方向的实测客流",
        f"共同拟合训练样本 · 排除两地假期和内地补班 · {len(ordinary):,} 条",
    )
    weekday_names = list("一二三四五六日")
    for ax, port in zip(axes, PORT_NAMES, strict=True):
        for direction, color, marker, shift in (
            ("arrival", ARRIVAL_COLOR, "o", -0.10),
            ("departure", DEPARTURE_COLOR, "^", 0.10),
        ):
            rows = summary.loc[(port, direction)]
            middle = rows["median"]
            spread = np.vstack([middle - rows["lower"], rows["upper"] - middle]) / 10000
            ax.errorbar(
                rows.index + shift, middle / 10000, yerr=spread, fmt=f"{marker}-",
                capsize=2.5, linewidth=1.35, markersize=4.6, color=color, label=DIRECTION_NAMES[direction],
            )
        ax.set_title(PORT_NAMES[port], loc="left", fontsize=12)
        ax.set_xticks(range(7), weekday_names)
        ax.set_xlim(-0.45, 6.45)
        ax.grid(axis="y")
    figure.supylabel("实测客流（万人次）", x=0.041, y=0.465, fontsize=11)
    figure.supxlabel("星期几", y=0.07, fontsize=11)
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="center right", bbox_to_anchor=(0.973, 0.798), ncols=2, frameon=False)
    return figure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    set_style()
    traffic, daily = read_traffic(read_full_traffic())
    save_png(plot_trends(traffic), "daily_trends_scatter.png", output_dir=args.output_dir)
    save_png(plot_holidays(traffic, daily), "calendar_comparison_report.png", output_dir=args.output_dir)
    training = prepare_relationship_samples()["训练期"]
    save_png(plot_weekday_interaction(training), "weekday_port_direction.png", output_dir=args.output_dir)


if __name__ == "__main__":
    main()
