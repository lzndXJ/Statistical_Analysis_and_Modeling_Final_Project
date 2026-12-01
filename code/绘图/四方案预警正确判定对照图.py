"""Compare correct P80 validation decisions at each scheme's best F2 cutoff."""

from 公共.绘图设置 import INK, MUTED, set_style
from 公共.预警绘图设置 import read_best_alert_metrics, save_alert_figure
from matplotlib import pyplot as plt
from matplotlib.ticker import MaxNLocator, StrMethodFormatter


OUTPUT_NAME = "四方案预警正确判定对照图"


def build_figure():
    set_style()
    metrics = read_best_alert_metrics(["全部记录"]).loc["全部记录"]
    positions = range(len(metrics))
    total = int(metrics["n_rows"].iloc[0])
    high = int(metrics["n_actual_high"].iloc[0])
    ordinary = total - high

    figure, ax = plt.subplots(figsize=(13, 5.6))
    figure.subplots_adjust(left=0.215, right=0.965, top=0.738, bottom=0.160)
    hits = ax.barh(positions, metrics["tp"], height=0.54, color="#0072B2",
                   label="报中高客流")
    correct_nonalerts = ax.barh(positions, metrics["tn"], height=0.54, left=metrics["tp"],
                               color="#B6C6D7", label="普通客流正确未预警")
    ax.bar_label(hits, labels=[f"{count:,}" for count in metrics["tp"]], label_type="center",
                 color="white", fontsize=11, fontweight="bold")
    ax.bar_label(correct_nonalerts, labels=[f"{count:,}" for count in metrics["tn"]],
                 label_type="center", color=INK, fontsize=11, fontweight="bold")
    ax.bar_label(correct_nonalerts, labels=[f"合计 {count:,}" for count in metrics["tp"] + metrics["tn"]],
                 padding=8, color=INK, fontsize=11, fontweight="bold")

    ax.set_yticks(positions, labels=metrics.index)
    ax.set_ylim(len(metrics) - 0.45, -0.55)
    ax.set_xlim(0, total)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.set_xlabel("判对的记录数（条）", labelpad=9)
    ax.tick_params(axis="both", pad=8)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="x")

    figure.text(0.075, 0.931, "四种预警方案判对的记录数", fontsize=20, fontweight="bold")
    figure.text(0.075, 0.863,
                f"验证期共 {total:,} 条记录，其中实际高客流 {high:,} 条，普通客流 {ordinary:,} 条。",
                fontsize=11, color=MUTED)
    figure.legend(handles=[hits, correct_nonalerts], loc="lower left",
                  bbox_to_anchor=(0.207, 0.751), ncol=2, frameon=False, fontsize=11)
    return figure


if __name__ == "__main__":
    save_alert_figure(build_figure(), OUTPUT_NAME)
