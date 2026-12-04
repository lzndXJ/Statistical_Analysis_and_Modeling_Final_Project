"""按原版样式绘制各口岸方向的实测客流和定版预警命中。"""

import pandas as pd
from matplotlib.dates import DateFormatter, MonthLocator
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

from .客流折线 import DIRECTION_LABELS, PORT_LABELS
from .绘图设置 import MUTED, plt, save_png, set_style
from .预警绘图设置 import read_validation_alerts, validation_parser
from 分类四方案最终对照 import BAYES_SCHEME, SCHEMES
from 回归公共模块 import GROUPS, TRAIN_END, VALIDATION_END


def group_label(port, direction):
    return f"{PORT_LABELS[port]}{DIRECTION_LABELS[direction]}"


def build_figure(validation, alerts, port, direction):
    set_style()
    label = group_label(port, direction)
    dates = pd.date_range(TRAIN_END + pd.Timedelta(days=1), VALIDATION_END)
    selected = (validation["control_point"].eq(port) & validation["direction"].eq(direction)).to_numpy()
    sample = validation.loc[selected].set_index("date", verify_integrity=True)
    if sample.empty or not sample.index.isin(dates).all():
        raise ValueError(f"{label}需要验证期内的客流与预警记录。")
    passengers = sample["passengers"].reindex(dates)
    p80 = int(sample["min_high_passengers"].drop_duplicates().item())
    actual_high = sample["actual_high"].to_numpy()
    hit = sample.loc[alerts[selected] & actual_high]

    figure, ax = plt.subplots(figsize=(13.3, 5.8))
    figure.subplots_adjust(left=0.090, right=0.969, top=0.746, bottom=0.137)
    observed, = ax.plot(dates, passengers, color="#627992", linewidth=1.25, zorder=2,
                        label="实测客流")
    cutoff = ax.axhline(p80, color="#818E9F", linestyle="--", linewidth=1.45,
                        label=f"P80 人数线 · {p80:,} 人次")
    hits = ax.scatter(hit.index, hit["passengers"], marker="o", color="#0072B2",
                      edgecolors="white", linewidths=0.65, s=29, zorder=4, clip_on=False,
                      label=f"报中高客流 · {len(hit)} / {actual_high.sum()} 天")
    half_day = pd.Timedelta(hours=12)
    ax.set_xlim(dates[0] - half_day, dates[-1] + half_day)
    ax.set_ylim(0, max(p80, passengers.max()) * 1.12)
    ax.xaxis.set_major_locator(MonthLocator())
    ax.xaxis.set_major_formatter(DateFormatter("%Y-%m"))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.set_xlabel("预测目标日", labelpad=9)
    ax.set_ylabel("实测客流（人次）", labelpad=11)
    ax.tick_params(axis="both", pad=7)
    ax.grid(axis="both")

    figure.legend(handles=[observed, cutoff, hits], loc="lower left",
                  bbox_to_anchor=(0.082, 0.767), ncol=3, frameon=False, fontsize=10.5)
    figure.text(0.090, 0.931, f"{label}客流与成功预警", fontsize=20, fontweight="bold")
    figure.text(0.090, 0.864, f"{dates[0]:%Y-%m-%d} 至 {dates[-1]:%Y-%m-%d} · {BAYES_SCHEME}",
                fontsize=11, color=MUTED)
    return figure


def plot_port_direction(port, direction, *, allow_all_groups=False):
    parser = validation_parser(f"绘制{group_label(port, direction)}验证期的客流与成功预警。")
    if allow_all_groups:
        parser.add_argument("--all-groups", action="store_true", help="分别绘制六个口岸方向的时间轴")
    args = parser.parse_args()
    groups = GROUPS if getattr(args, "all_groups", False) else ((port, direction),)
    validation, alerts = read_validation_alerts(args.evaluation_dir)
    selected_alerts = alerts[SCHEMES.index(BAYES_SCHEME)]
    for group in groups:
        filename = f"{group_label(*group)}客流与预警时间轴.png"
        save_png(build_figure(validation, selected_alerts, *group), filename, output_dir=args.output_dir)
