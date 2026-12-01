"""Read the P80 validation results at each scheme's best F2 cutoff."""

import sys
from pathlib import Path

import pandas as pd

from 公共.绘图设置 import FIGURE_DIR, save_png
from 回归公共模块 import HIGH_TRAFFIC_PERCENTILE, KEY

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "预警建模"))

from 高客流预警 import OUTPUT_DIR
from 预警优化公共模块 import holiday_calendar


ALERT_FIGURE_DIR = FIGURE_DIR / "分类模型"


ALERT_STYLES = {
    "朴素贝叶斯": ("#0072B2", "^"),
    "逻辑回归": ("#8B519A", "D"),
    "加入星期交互": ("#007B5C", "P"),
    "加假期前后及入出境方向": ("#B85E00", "s"),
}


def read_best_alert_metrics(scopes):
    metrics = pd.read_csv(OUTPUT_DIR / "验证期分组指标.csv", float_precision="round_trip")
    selected = metrics.loc[
        metrics["percentile"].eq(HIGH_TRAFFIC_PERCENTILE)
        & metrics["threshold_stage"].eq("各自选定门槛")
        & metrics["scope"].isin(scopes)
    ]
    indexed = selected.set_index(["scope", "scheme"], verify_integrity=True)
    order = pd.MultiIndex.from_product([scopes, ALERT_STYLES], names=indexed.index.names)
    rows = indexed.reindex(order)[["n_rows", "n_actual_high", "n_alerts", "tp", "tn", "alert_threshold"]]
    if rows.isna().to_numpy().any() or rows["n_actual_high"].le(0).any():
        raise ValueError("Each plotted scheme must have metrics for the requested validation groups.")
    if not rows[["n_rows", "n_actual_high"]].groupby(level="scope").nunique().eq(1).all().all():
        raise ValueError("Within each comparison group, all schemes must use the same validation sample.")
    return rows


def read_best_alert_predictions():
    daily = pd.read_csv(
        OUTPUT_DIR / "验证期逐日预警.csv", parse_dates=["date"], float_precision="round_trip",
    )
    if (set(daily["percentile"]) != {HIGH_TRAFFIC_PERCENTILE}
            or set(daily["scheme"]) != set(ALERT_STYLES)
            or daily.duplicated([*KEY, "scheme"]).any()):
        raise ValueError("Expected one P80 prediction per validation record and scheme.")
    limits = read_best_alert_metrics(["全部记录"]).loc["全部记录", "alert_threshold"]
    thresholds = daily["scheme"].map(limits)
    return daily.assign(alert_threshold=thresholds, alert=daily["probability"].ge(thresholds))


def calendar_for(dates):
    calendar = holiday_calendar().reindex(dates)
    if calendar.isna().to_numpy().any():
        raise ValueError("The calendar must cover all dates in the plotted validation records.")
    return calendar


def save_alert_figure(figure, stem):
    save_png(figure, f"{stem}.png", output_dir=ALERT_FIGURE_DIR)
