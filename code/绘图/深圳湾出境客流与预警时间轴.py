"""Mark correct high-traffic alerts for the selected scheme throughout validation."""

import argparse
import json

import numpy as np
import pandas as pd

from 公共.绘图设置 import MUTED, set_style
from 公共.客流折线 import DIRECTION_LABELS, PORT_LABELS
from 公共.预警绘图设置 import OUTPUT_DIR, read_best_alert_predictions, save_alert_figure
from matplotlib import pyplot as plt
from matplotlib.dates import DateFormatter, MonthLocator
from matplotlib.ticker import MaxNLocator, StrMethodFormatter
from 回归公共模块 import GROUP_FIELDS, GROUPS, TRAIN_END, VALIDATION_END


DEFAULT_GROUP = ("Shenzhen Bay", "departure")
HIT_COLOR = "#0072B2"


def build_figure(rows, group_label):
    set_style()
    dates = pd.date_range(TRAIN_END + pd.Timedelta(days=1), VALIDATION_END)
    case = rows.set_index("date", verify_integrity=True)
    limits = case[["min_high_passengers", "alert_threshold"]].drop_duplicates()
    if (len(limits) != 1 or not case.index.isin(dates).all()
            or case[["actual_passengers", "actual_high", "alert"]].isna().to_numpy().any()):
        raise ValueError(f"Expected aligned P80 validation results for {group_label}.")
    passenger_limit = limits["min_high_passengers"].iat[0]
    case = case.reindex(dates)
    passengers = case["actual_passengers"]
    high = case["actual_high"].eq(True)
    hit = high & case["alert"].eq(True)

    figure, ax = plt.subplots(figsize=(13.3, 5.8))
    figure.subplots_adjust(left=0.090, right=0.969, top=0.746, bottom=0.137)
    traffic, = ax.plot(dates, passengers, color="#627992", linewidth=1.25, zorder=2,
                       label="实测客流")
    cutoff = ax.axhline(passenger_limit, color="#818E9F", linestyle="--", linewidth=1.45,
                       label=f"P80 人数线 · {passenger_limit:,.0f} 人次")
    hits = ax.scatter(dates[hit], passengers[hit], marker="o", color=HIT_COLOR,
                      edgecolors="white", linewidths=0.65, s=29, zorder=4, clip_on=False,
                      label=f"报中高客流 · {hit.sum()} / {high.sum()} 天")
    ax.set_xlim(dates[0] - pd.Timedelta(hours=12), dates[-1] + pd.Timedelta(hours=12))
    ax.set_ylim(0, max(passenger_limit, np.nanmax(passengers.to_numpy())) * 1.12)
    ax.xaxis.set_major_locator(MonthLocator())
    ax.xaxis.set_major_formatter(DateFormatter("%Y-%m"))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.set_xlabel("预测目标日", labelpad=9)
    ax.set_ylabel("实测客流（人次）", labelpad=11)
    ax.tick_params(axis="both", pad=7)
    ax.grid(axis="both")

    figure.legend(handles=[traffic, cutoff, hits], loc="lower left",
                  bbox_to_anchor=(0.082, 0.767), ncol=3, frameon=False, fontsize=10.5)
    figure.text(0.090, 0.931, f"{group_label}客流与成功预警", fontsize=20, fontweight="bold")
    figure.text(0.090, 0.864, f"{dates[0]:%Y-%m-%d} 至 {dates[-1]:%Y-%m-%d}",
                fontsize=11, color=MUTED)
    return figure


def main():
    parser = argparse.ArgumentParser(description="绘制定版预警方案的验证期客流与预警时间轴。")
    parser.add_argument("--all-groups", action="store_true", help="绘制六个口岸方向，默认绘制深圳湾出境。")
    args = parser.parse_args()
    groups = GROUPS if args.all_groups else (DEFAULT_GROUP,)
    saved = json.loads((OUTPUT_DIR / "预警模型参数.json").read_text(encoding="utf-8"))
    scheme = saved["selected"]["scheme"]
    daily = read_best_alert_predictions()
    by_group = daily.loc[daily["scheme"].eq(scheme)].groupby(GROUP_FIELDS)
    for port, direction in groups:
        label = f"{PORT_LABELS[port]}{DIRECTION_LABELS[direction]}"
        rows = by_group.get_group((port, direction))
        save_alert_figure(build_figure(rows, label), f"{label}客流与预警时间轴")


if __name__ == "__main__":
    main()
