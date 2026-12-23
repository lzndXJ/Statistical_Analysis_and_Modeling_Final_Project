"""按方向绘制实测、预计客流及预警结果，导出至本地临时目录。"""

import pandas as pd
from matplotlib.dates import DateFormatter, MonthLocator
from matplotlib.ticker import PercentFormatter

from 公共模块.文件读写 import EVAL, ROOT
from 公共模块.项目配置 import DIRECTION_NAMES, PORT_NAMES
from 绘图设置 import MUTED, plt, save_png


def main():
    data = pd.read_csv(EVAL / "测试期逐日结果.csv", parse_dates=["date"])
    for (port, direction), part in data.groupby(["control_point", "direction"]):
        name = PORT_NAMES[port] + DIRECTION_NAMES[direction]
        fig, (top, bottom) = plt.subplots(2, 1, figsize=(12, 6.3), sharex=True)
        fig.subplots_adjust(hspace=.3, top=.84, left=.1, right=.96, bottom=.1)
        fig.text(.065, .92, name + "的客流与预警", fontsize=17, weight="bold")
        top.plot(part.date, part.actual_passengers / 10000, color="#165680", label="实测")
        top.plot(part.date, part.predicted_passengers / 10000, color="#BF5A17", label="预计")
        top.axhline(part.min_high_passengers.iloc[0] / 10000, c=MUTED, ls="--", label="高客流人数线")
        top.set_ylabel("客流（万人次）")
        bottom.axhline(part.alert_threshold.iloc[0], ls="--", c=MUTED, label="预警门槛")
        for (actual, alert), color, label in [
            ((0, 0), "#A9B6C1", "正确未预警"), ((1, 1), "#00796C", "命中"),
            ((0, 1), "#CB7C14", "误报"), ((1, 0), "#B02A50", "漏报"),
        ]:
            subset = part[(part.actual_high == actual) & (part.alert == alert)]
            bottom.scatter(subset.date, subset.probability, label=label, color=color, s=22, zorder=3)
        bottom.yaxis.set_major_formatter(PercentFormatter(1))
        bottom.xaxis.set_major_locator(MonthLocator())
        bottom.xaxis.set_major_formatter(DateFormatter("%Y-%m"))
        bottom.set_ylabel("高客流概率")
        for ax in (top, bottom):
            ax.legend(ncol=5, loc="lower right", bbox_to_anchor=(1, 1), frameon=False)
            ax.grid(axis="y")
        save_png(fig, name + ".png", output_dir=ROOT / "tmp" / "分方向回放")
