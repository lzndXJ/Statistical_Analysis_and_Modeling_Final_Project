"""Plot signed errors of the selected passenger regression by date category."""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.绘图设置 import MUTED, plt, save_png, set_style
from 回归公共模块 import KEY, ROOT, TEST_END, TEST_START, read_analysis_table
from 回归模型.测试期回归MAE对照图 import OUTPUT
from 探索分析.绘制变量关系图 import DAY_STYLES, DAY_TYPES, header


DAILY = ROOT / "docs" / "最终评估" / "测试期逐日结果.csv"
FILENAME = "signed_regression_errors.png"


def read_test_errors(path):
    forecasts = pd.read_csv(path, parse_dates=["date"], float_precision="round_trip")
    calendar = read_analysis_table(end_date=TEST_END)
    calendar = calendar.loc[calendar["date"].between(TEST_START, TEST_END)]
    rows = forecasts.merge(calendar, on=KEY, validate="one_to_one")
    if len(rows) != len(forecasts) or len(rows) != len(calendar):
        raise ValueError("Predictions and the fixed test calendar must cover the same records.")
    if not rows["actual_passengers"].eq(rows["passengers"]).all():
        raise ValueError("Actual passenger counts differ between the two sources.")

    holiday = rows["hk_holiday"].eq(1) | rows["mainland_holiday"].eq(1)
    makeup = rows["mainland_makeup_workday"].eq(1)
    if (holiday & makeup).any():
        raise ValueError("Holiday and makeup classifications overlap.")
    rows["day_type"] = np.select(
        [holiday, makeup, rows["is_weekend"].eq(1)],
        [DAY_TYPES[2], DAY_TYPES[3], DAY_TYPES[1]],
        default=DAY_TYPES[0],
    )
    rows["signed_error"] = rows["predicted_passengers"] - rows["actual_passengers"]
    return rows


def build_figure(rows):
    set_style()
    figure, axes = plt.subplots(2, 2, figsize=(10.4, 6.9), sharex=True, sharey=True)
    figure.subplots_adjust(left=0.115, right=0.973, bottom=0.135, top=0.75, wspace=0.17, hspace=0.32)
    header(figure, "星期交互降雨回归的客流预测误差",
           f"测试期 · {len(rows):,} 条 · 误差为预计人次减实测人次，正值为高估")
    for ax, category, (color, _) in zip(axes.flat, DAY_TYPES, DAY_STYLES, strict=True):
        sample = rows.loc[rows["day_type"].eq(category)]
        error = sample["signed_error"] / 10000
        x = sample["predicted_passengers"] / 10000
        ax.axhline(0, color=MUTED, linewidth=1, linestyle=(0, (4, 3)), zorder=2)
        ax.scatter(x, error, color=color, alpha=0.58, s=16, linewidths=0, zorder=3)
        ax.set_title(f"{category} · {len(sample)} 条 · 中位误差 {error.median():+.2f} 万人次",
                     loc="left", fontsize=11)
        ax.grid(axis="y")
    figure.supxlabel("预计客流（万人次）", fontsize=11, y=0.052)
    figure.supylabel("预计减实测（万人次）", fontsize=11, x=0.043, y=0.47)
    return figure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", type=Path, default=DAILY)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    args = parser.parse_args()
    save_png(build_figure(read_test_errors(args.daily)), FILENAME, output_dir=args.output_dir)


if __name__ == "__main__":
    main()
