"""Plot the share of actual high traffic correctly warned in four validation settings."""

from 公共.绘图设置 import set_style
from 公共.预警绘图设置 import (
    ALERT_STYLES,
    calendar_for,
    read_best_alert_metrics,
    read_best_alert_predictions,
    save_alert_figure,
)
from matplotlib import pyplot as plt
from matplotlib.ticker import MultipleLocator, PercentFormatter


OUTPUT_NAME = "不同场景高客流报中率点图"
SCOPES = {
    "普通工作日": "普通工作日",
    "普通周末": "普通周末",
    "两地至少一地放假": "假期当天",
}


def holiday_eve_departure_metrics():
    daily = read_best_alert_predictions()
    calendar = calendar_for(daily["date"])
    departures = daily.loc[calendar["holiday_eve"].to_numpy() & daily["direction"].eq("departure")]
    counts = departures.assign(hit=departures["actual_high"] & departures["alert"]).groupby("scheme").agg(
        n_actual_high=("actual_high", "sum"),
        tp=("hit", "sum"),
    ).reindex(ALERT_STYLES)
    if counts.isna().to_numpy().any() or counts["n_actual_high"].nunique() != 1:
        raise ValueError("Holiday-eve departures must be aligned across schemes.")
    if counts["n_actual_high"].iloc[0] <= 0:
        raise ValueError("The validation sample must include high-traffic holiday-eve departures.")
    return counts


def build_figure():
    set_style()
    metrics = read_best_alert_metrics(SCOPES)
    eve = holiday_eve_departure_metrics()
    panels = [(label, metrics.loc[scope]) for scope, label in SCOPES.items()]
    panels.append(("假期前一天出境", eve))

    figure, axes = plt.subplots(2, 2, figsize=(12, 7.8), sharex=True, sharey=True)
    figure.subplots_adjust(left=0.232, right=0.965, top=0.839, bottom=0.135,
                           wspace=0.21, hspace=0.45)
    for ax, (label, group) in zip(axes.flat, panels, strict=True):
        actual = int(group["n_actual_high"].iloc[0])
        ax.set_title(f"{label} · 实际高客流 {actual} 条", loc="left",
                     fontsize=12.5, fontweight="bold", pad=11)
        for position, (scheme, (color, marker)) in enumerate(ALERT_STYLES.items()):
            hits = int(group.at[scheme, "tp"])
            rate = hits / actual
            ax.scatter(rate, position, color=color, marker=marker, s=62, zorder=3, clip_on=False)
            near_left = rate < 0.2
            ax.annotate(f"{hits} 条", (rate, position), textcoords="offset points",
                        xytext=(9 if near_left else -9, 0),
                        ha="left" if near_left else "right", va="center", fontsize=10.5)
        ax.set_yticks(range(len(ALERT_STYLES)), labels=ALERT_STYLES)
        ax.tick_params(axis="y", pad=9)
        ax.tick_params(axis="x", labelbottom=True, pad=6)
        ax.grid(axis="x")
        ax.spines["left"].set_visible(False)
    axes[0, 0].set_xlim(0, 1)
    axes[0, 0].set_ylim(len(ALERT_STYLES) - 0.45, -0.55)
    axes[0, 0].xaxis.set_major_locator(MultipleLocator(0.25))
    axes[0, 0].xaxis.set_major_formatter(PercentFormatter(1, decimals=0))

    figure.text(0.075, 0.938, "不同场景报中了多少高客流", fontsize=20, fontweight="bold")
    figure.supxlabel("高客流报中率", x=0.598, y=0.052, fontsize=11.5)
    return figure


if __name__ == "__main__":
    save_alert_figure(build_figure(), OUTPUT_NAME)
