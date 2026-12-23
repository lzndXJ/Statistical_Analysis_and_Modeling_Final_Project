"""实测客流、星期规律、降雨预报与达线比例。"""

import numpy as np
import matplotlib.dates as mdates
from matplotlib.ticker import MultipleLocator, PercentFormatter

from 公共模块.项目配置 import DIRECTION_NAMES, GROUPS, HIGH_PSR_LABEL, HIGH_TRAFFIC_PERCENTILE, PORT_NAMES
from 数据准备.merge_traffic_calendar import read_full_traffic
from 描述统计 import calendar_views, read_traffic
from 相关分析 import DAY_TYPES, prepare_relationship_samples, weekday_deviations
from 绘图设置 import MUTED, plt, save_png

THRESHOLD_LINE = "#54677B"


def header(figure, title, subtitle):
    figure.text(0.064, 0.941, title, fontsize=19, weight="bold", va="top")
    figure.text(0.064, 0.862, subtitle, fontsize=10.5, color=MUTED, va="top")


def plot_calendar(samples):
    figure, ax = plt.subplots(figsize=(9.1, 4.7))
    figure.subplots_adjust(left=0.12, right=0.97, top=0.71, bottom=0.13)
    header(
        figure, "日期类别与实际高客流",
        f"达到本方向训练期 P{HIGH_TRAFFIC_PERCENTILE} 人数线的记录比例",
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


def plot_weekday_correlation(validation):
    group = validation.loc[
        validation["control_point"].eq("Lo Wu") & validation["direction"].eq("arrival")
    ]
    fields = ["lag_7", "passengers"]
    sunday = group["weekday"].eq(7)
    example = group["date"].eq("2025-09-21")
    figure, axes = plt.subplots(1, 2, figsize=(10.6, 5.5))
    figure.subplots_adjust(left=0.09, right=0.975, top=0.70, bottom=0.20, wspace=0.29)
    header(
        figure, "罗湖入境客流与星期规律",
        f"验证期同一批 {len(group)} 对观测 · 每个点对应相隔七天的两次客流 · 单位为万人次",
    )
    panels = (
        (group[fields], "直接比较客流", "客流", (4, -79), ".2f"),
        (weekday_deviations(group, fields), "减去各自的星期均值", "客流与均值之差", (56, -42), "+.2f"),
    )
    for ax, (pair, title, label, offset, fmt) in zip(axes, panels, strict=True):
        x, y = pair["lag_7"] / 10000, pair["passengers"] / 10000
        ax.set_title(f"{title}     r = {x.corr(y):.3f}", loc="left", fontsize=13, pad=12)
        ax.set(xlabel=f"上周同日{label}", ylabel=f"目标日{label}")
        ax.grid()
        if ax is axes[1]:
            ax.axvline(0, color=MUTED, lw=1, ls="--")
            ax.axhline(0, color=MUTED, lw=1, ls="--")
        for mask, color, marker, legend in (
            (~sunday, "#8499AC", "o", "周一至周六"),
            (sunday & ~example, "#0072B2", "^", "周日"),
        ):
            ax.scatter(x[mask], y[mask], s=25, c=color, marker=marker, alpha=0.70,
                       edgecolors="none", label=legend)
        a, b = x[example].item(), y[example].item()
        ax.scatter(a, b, s=70, color="#C14B00", marker="D", zorder=4,
                   edgecolors="white", label="2025 年 9 月 14 日与 21 日（均为周日）")
        ax.annotate(
            f"上周  {a:{fmt}}\n本周  {b:{fmt}}", (a, b), xytext=offset,
            textcoords="offset points", ha="center", va="center", fontsize=10,
            color="#9A3E00", arrowprops={"arrowstyle": "-", "color": "#C14B00", "shrinkB": 5},
        )
        ax.margins(x=0.10, y=0.10)
        ax.xaxis.set_major_locator(MultipleLocator(4))
        ax.yaxis.set_major_locator(MultipleLocator(4))
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="center", bbox_to_anchor=(0.52, 0.047), ncols=3)
    return figure


def plot_rain(validation):
    figure, ax = plt.subplots(figsize=(9.1, 4.8))
    figure.subplots_adjust(left=0.145, right=0.97, top=0.70, bottom=0.23)
    header(
        figure, "降雨预报等级与实际客流水平",
        f"验证期 · 相对客流为实测人次除以该方向训练期 P{HIGH_TRAFFIC_PERCENTILE} 人数线",
    )
    day_types = DAY_TYPES[:3]
    weather_groups = (
        (0, "其余有效档", "#0072B2"),
        (1, HIGH_PSR_LABEL, "#B65B00"),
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
    ax.axvline(1, color=THRESHOLD_LINE, linewidth=1.2, linestyle=(0, (4, 3)))
    ax.set(
        yticks=np.arange(len(day_types)), yticklabels=day_types,
        xlabel=f"实际客流 ÷ 本方向 P{HIGH_TRAFFIC_PERCENTILE} 人数线", ylim=(len(day_types) - 0.49, -0.49),
    )
    ax.grid(axis="x")
    ax.legend(handles, [label for _, label, _ in weather_groups],
              loc="lower right", bbox_to_anchor=(1.0, 1.04), ncols=2)
    counts = "   ·   ".join(
        f"{day} {low:,} / {high:,}" for day, (low, high) in zip(day_types, sizes)
    )
    figure.text(0.064, 0.081, f"样本量（其余有效档 / {HIGH_PSR_LABEL}）  {counts}", color=MUTED, fontsize=9)
    return figure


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
        figure, "普通日期的入境和出境客流规律",
        f"训练期 · 点为中位数，竖线为四分位区间 · {len(ordinary):,} 条",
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
    traffic, daily = read_traffic(read_full_traffic())
    samples = prepare_relationship_samples()
    save_png(plot_trends(traffic), "01_逐日客流.png")
    save_png(plot_weekday_correlation(samples["验证期"]), "02_上周客流与星期规律.png")
    save_png(plot_weekday_interaction(samples["训练期"]), "03_方向与星期.png")
    save_png(plot_holidays(traffic, daily), "04_日期类别与客流.png")
    save_png(plot_rain(samples["验证期"]), "05_降雨预报与客流.png")
    save_png(plot_calendar(samples), "06_高客流比例.png")
