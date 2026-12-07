"""Plot observed predictor–outcome relationships in the development period."""

import argparse
import sys
from math import ceil
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from 公共.绘图设置 import MUTED, plt, save_png, set_style
from matplotlib.lines import Line2D
from matplotlib.ticker import MultipleLocator, PercentFormatter
from 回归公共模块 import GROUP_FIELDS, GROUPS, HISTORY_FIELDS, ROOT, prepare_train_validation


OUTPUT_DIR = ROOT / "docs" / "探索分析" / "图表"
DAY_TYPES = ("普通工作日", "普通周末", "两地任一放假", "内地补班")
DAY_STYLES = (
    ("#0072B2", "o"),
    ("#B65B00", "^"),
    ("#008264", "s"),
    ("#85558C", "D"),
)
PORT_NAMES = {
    "Lo Wu": "罗湖",
    "Lok Ma Chau Spur Line": "落马洲支线",
    "Shenzhen Bay": "深圳湾",
}
DIRECTION_NAMES = {"arrival": "入境", "departure": "出境"}
P80_LINE = "#54677B"


def prepare_relationship_samples():
    """Match the fitted development samples and the frozen P80 label definition."""
    train, validation = prepare_train_validation()
    p80 = (
        train.groupby(GROUP_FIELDS)["passengers"]
        .quantile(0.80).round(1).map(ceil).rename("p80")
    )
    samples = {}
    for period, data in (("训练期", train), ("验证期", validation)):
        rows = data.dropna(subset=[*HISTORY_FIELDS, "rain_high"]).join(p80, on=GROUP_FIELDS)
        holiday = rows["hk_holiday"].eq(1) | rows["mainland_holiday"].eq(1)
        makeup = rows["mainland_makeup_workday"].eq(1)
        if (holiday & makeup).any():
            raise ValueError("Holiday and makeup classifications overlap.")
        rows["day_type"] = np.select(
            [holiday, makeup, rows["is_weekend"].eq(1)],
            [DAY_TYPES[2], DAY_TYPES[3], DAY_TYPES[1]],
            default=DAY_TYPES[0],
        )
        rows["actual_high"] = rows["passengers"].ge(rows["p80"])
        rows["lag7_high"] = rows["lag_7"].ge(rows["p80"])
        rows["relative_passengers"] = rows["passengers"] / rows["p80"]
        samples[period] = rows
    return samples


def header(figure, title, subtitle):
    figure.text(0.064, 0.941, title, fontsize=19, weight="bold", va="top")
    figure.text(0.064, 0.862, subtitle, fontsize=10.5, color=MUTED, va="top")


def plot_calendar(samples):
    figure, ax = plt.subplots(figsize=(9.1, 4.7))
    figure.subplots_adjust(left=0.12, right=0.97, top=0.71, bottom=0.13)
    header(
        figure, "日期类别与实际高客流",
        "达到本方向训练期 P80 人数线的记录比例",
    )
    offsets = (-0.185, 0.185)
    positions = np.arange(len(DAY_TYPES))
    for (period, rows), color, offset in zip(samples.items(), ("#9FB9CB", "#006BA1"), offsets):
        grouped = rows.groupby("day_type")["actual_high"]
        totals = grouped.size().reindex(DAY_TYPES)
        highs = grouped.sum().reindex(DAY_TYPES)
        rates = highs / totals
        ax.bar(positions + offset, rates, width=0.31, color=color, label=period)
        for x, rate, high, total in zip(positions + offset, rates, highs, totals):
            ax.text(
                x, rate + 0.024, f"{rate:.1%}\n{high:,}/{total:,}",
                ha="center", va="bottom", fontsize=9,
            )
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.04), ncols=2)
    ax.set(
        xticks=positions, xticklabels=DAY_TYPES,
        ylim=(0, 1.03), ylabel="实际高客流占比",
    )
    ax.yaxis.set_major_locator(MultipleLocator(0.2))
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y")
    return figure


def plot_history(validation):
    figure, axes = plt.subplots(2, 3, figsize=(10.6, 7.4), sharex=True, sharey=True)
    figure.subplots_adjust(left=0.10, right=0.97, bottom=0.185, top=0.776, wspace=0.15, hspace=0.30)
    header(
        figure, "上周同方向客流与目标日实测客流",
        "验证期 · 每点对应一个目标日、一个口岸方向 · 横竖虚线为该方向 P80 人数线",
    )
    max_count = validation[["passengers", "lag_7"]].to_numpy().max()
    upper_limit = ceil(max_count / 50000) * 5
    groups = sorted(GROUPS, key=lambda group: group[1] == "departure")
    for ax, (point, direction) in zip(axes.flat, groups):
        group = validation.loc[
            validation["control_point"].eq(point) & validation["direction"].eq(direction)
        ]
        for day_type, (color, marker) in zip(DAY_TYPES, DAY_STYLES):
            rows = group.loc[group["day_type"].eq(day_type)]
            ax.scatter(
                rows["lag_7"] / 10000, rows["passengers"] / 10000,
                s=20, c=color, marker=marker, alpha=0.61, edgecolors="none",
            )
        line = group["p80"].iloc[0] / 10000
        ax.axvline(line, color=P80_LINE, linewidth=1, linestyle=(0, (4, 3)))
        ax.axhline(line, color=P80_LINE, linewidth=1, linestyle=(0, (4, 3)))
        ax.set_title(f"{PORT_NAMES[point]}{DIRECTION_NAMES[direction]}  ·  {len(group)} 条", loc="left")
        ax.set(xlim=(-0.4, upper_limit), ylim=(-0.4, upper_limit))
        ax.xaxis.set_major_locator(MultipleLocator(5))
        ax.yaxis.set_major_locator(MultipleLocator(5))
        ax.grid()
    figure.supxlabel("D−7 日同方向客流（万人次）", y=0.097, x=0.53, fontsize=11)
    figure.supylabel("目标日实测客流（万人次）", x=0.041, y=0.48, fontsize=11)
    handles = [
        Line2D([], [], linestyle="none", marker=marker, color=color, markersize=6, label=day)
        for day, (color, marker) in zip(DAY_TYPES, DAY_STYLES)
    ]
    figure.legend(handles=handles, loc="center", bbox_to_anchor=(0.53, 0.045), ncols=4)
    return figure


def plot_rain(validation):
    figure, ax = plt.subplots(figsize=(9.1, 4.8))
    figure.subplots_adjust(left=0.145, right=0.97, top=0.70, bottom=0.23)
    header(
        figure, "降雨预报等级与实际客流水平",
        "验证期 · 相对客流为实测人次除以该方向训练期 P80 人数线",
    )
    day_types = DAY_TYPES[:3]
    weather_groups = (
        (0, "其余有效档", "#0072B2"),
        (1, "中高或高", "#B65B00"),
    )
    sizes = np.zeros((len(day_types), 2), dtype=int)
    handles = []
    for column, (flag, label, color) in enumerate(weather_groups):
        by_day = [
            validation.loc[
                validation["day_type"].eq(day) & validation["rain_high"].eq(flag),
                "relative_passengers",
            ].to_numpy()
            for day in day_types
        ]
        sizes[:, column] = [len(values) for values in by_day]
        offset = (-0.18, 0.18)[column]
        parts = ax.boxplot(
            by_day, positions=np.arange(len(day_types)) + offset, widths=0.28,
            orientation="horizontal", manage_ticks=False, patch_artist=True,
            boxprops={"edgecolor": color, "facecolor": color, "alpha": 0.25},
            whiskerprops={"color": color}, capprops={"color": color},
            medianprops={"color": color, "linewidth": 1.8},
            flierprops={"marker": "o", "markersize": 3.4, "markeredgecolor": color, "alpha": 0.56},
        )
        handles.append(parts["boxes"][0])
    ax.axvline(1, color=P80_LINE, linewidth=1.2, linestyle=(0, (4, 3)))
    ax.set(
        yticks=np.arange(len(day_types)), yticklabels=day_types,
        xlabel="实际客流 ÷ 本方向 P80 人数线", ylim=(len(day_types) - 0.49, -0.49),
    )
    ax.grid(axis="x")
    ax.legend(handles, [label for _, label, _ in weather_groups],
              loc="lower right", bbox_to_anchor=(1.0, 1.04), ncols=2)
    counts = "   ·   ".join(
        f"{day} {low:,} / {high:,}" for day, (low, high) in zip(day_types, sizes)
    )
    figure.text(0.064, 0.081, f"样本量（其余有效档 / 中高或高）  {counts}", color=MUTED, fontsize=9)
    return figure


def build_figures():
    set_style()
    plt.rcParams.update({
        "font.family": "sans-serif",
        "legend.frameon": False,
        "pdf.fonttype": 42,
        "svg.fonttype": "none",
    })
    samples = prepare_relationship_samples()
    validation = samples["验证期"]
    yield "date_type_high_flow", plot_calendar(samples)
    yield "same_direction_lag7_scatter", plot_history(validation)
    yield "rain_forecast_passenger_boxplot", plot_rain(validation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    for name, figure in build_figures():
        save_png(figure, f"{name}.png", output_dir=args.output_dir)


if __name__ == "__main__":
    main()
