"""Draw the observations and four forecasts for a single port direction."""

from math import ceil

import pandas as pd

from .绘图设置 import COMPARISON_DIR, INK, MODEL_STYLES, MUTED, save_png, set_style
from matplotlib import pyplot as plt
from matplotlib.dates import DateFormatter, MonthLocator

from 回归公共模块 import (
    TRAIN_END, VALIDATION_END,
    read_analysis_table, read_validation_predictions,
)


PORT_LABELS = {
    "Lo Wu": "罗湖",
    "Lok Ma Chau Spur Line": "落马洲支线",
    "Shenzhen Bay": "深圳湾",
}
DIRECTION_LABELS = {"arrival": "入境", "departure": "出境"}


def build_figure(port, direction):
    set_style()
    fields = [f"pred_{model}" for model in MODEL_STYLES]
    validation = read_validation_predictions(
        read_analysis_table(), fields, prediction_dir=COMPARISON_DIR,
    )
    dates = pd.date_range(TRAIN_END + pd.Timedelta(days=1), VALIDATION_END)
    values = ["actual_passengers", *fields]
    selected_group = validation["control_point"].eq(port) & validation["direction"].eq(direction)
    sample = validation.loc[selected_group].set_index("date")[values]
    if sample.empty:
        raise ValueError(f"No validation records for {port}, {direction}.")
    # Missing dates remain on the axis and break the lines.
    series = sample.reindex(dates) / 10_000

    figure, ax = plt.subplots(figsize=(16.2, 7.1))
    figure.subplots_adjust(left=0.074, right=0.978, top=0.778, bottom=0.116)
    ax.plot(dates, series["actual_passengers"], label="实测", color=INK,
            linewidth=1.7, marker="o", markersize=3.7, markevery=15, zorder=6)
    for index, (model, style) in enumerate(MODEL_STYLES.items(), start=1):
        selected = model == "linear_weekday_rain"
        ax.plot(
            dates, series[f"pred_{model}"], label=style.label, color=style.color,
            linestyle=style.linestyle, marker=style.marker, markersize=3.7,
            markevery=(index * 2, 15), markeredgewidth=0.85,
            markerfacecolor=style.color if selected else "white",
            linewidth=1.45 if selected else 1.04, zorder=index,
        )

    # All six files use the same range for comparing levels across port directions.
    max_traffic = validation[values].max().max() / 10_000
    tick_step = 2
    upper = ceil(max_traffic * 1.05 / tick_step) * tick_step
    ax.set_yticks(range(0, upper + 1, tick_step))
    ax.set_ylim(0, upper)
    half_day = pd.Timedelta(hours=12)
    ax.set_xlim(dates[0] - half_day, dates[-1] + half_day)
    ax.xaxis.set_major_locator(MonthLocator())
    ax.xaxis.set_major_formatter(DateFormatter("%Y-%m"))
    ax.set_xlabel("日期", labelpad=10)
    ax.set_ylabel("客流（万人次）", labelpad=11)
    ax.grid(axis="both")
    ax.tick_params(axis="both", pad=7)

    title = f"{PORT_LABELS[port]}{DIRECTION_LABELS[direction]}实测客流与四种预测"
    figure.text(0.074, 0.938, title, fontsize=20, fontweight="bold")
    figure.text(
        0.074, 0.89, f"{dates[0]:%Y-%m-%d} 至 {dates[-1]:%Y-%m-%d} · {len(sample)} 天有验证记录",
        fontsize=11, color=MUTED,
    )
    figure.legend(*ax.get_legend_handles_labels(), ncol=len(fields) + 1, loc="upper left",
                  bbox_to_anchor=(0.07, 0.861), frameon=False, fontsize=11,
                  handlelength=2.9, columnspacing=1.8, markerscale=1.3)
    return figure


def plot_port_direction(port, direction):
    filename = f"{PORT_LABELS[port]}{DIRECTION_LABELS[direction]}实测与预测折线.png"
    save_png(build_figure(port, direction), filename)
