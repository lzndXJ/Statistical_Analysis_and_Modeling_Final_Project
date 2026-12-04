"""在固定测试期对比 #12 保留的四档客流回归。"""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "回归建模"))

from 回归公共模块 import CALENDAR_FLAGS, KEY, TEST_END, TEST_START, prepare_train_test, publish_artifact
from 四方案对照 import compare

MODEL_NAMES = {
    "linear_history": "历史客流回归",
    "linear_holiday": "节假日回归",
    "linear_rain": "降雨预报回归",
    "linear_weekday_rain": "星期交互降雨回归",
}
SELECTED = "linear_weekday_rain"
PREDICTION = "predicted_passengers"
METRICS_FILE = "回归测试指标.csv"


def evaluate(training, test):
    predictions, metrics = compare(training, test)
    metrics.insert(4, "scheme", metrics["model"].map(MODEL_NAMES))
    rows = predictions[[*KEY, "actual_passengers", f"pred_{SELECTED}"]].rename(
        columns={f"pred_{SELECTED}": PREDICTION}
    )
    rows = rows.join(test[[*CALENDAR_FLAGS, "forecast_psr"]])
    rows["error"] = rows[PREDICTION] - rows["actual_passengers"]
    under = rows.loc[rows["error"].lt(0)].nsmallest(3, "error").assign(case="低估")
    over = rows.loc[rows["error"].gt(0)].nlargest(3, "error").assign(case="高估")
    return metrics, pd.concat([under, over], ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="保存测试分组指标的目录")
    args = parser.parse_args()
    training, test = prepare_train_test()
    metrics, cases = evaluate(training, test)

    if args.output_dir is not None:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.output_dir) as staging:
            staged = Path(staging) / METRICS_FILE
            metrics.to_csv(staged, index=False, encoding="utf-8-sig", lineterminator="\n")
            publish_artifact(staged, args.output_dir)

    print(f"测试期 {TEST_START:%Y-%m-%d} 至 {TEST_END:%Y-%m-%d}，"
          f"{test['date'].nunique()} 天、{len(test)} 条")
    columns = ["scheme", "n_days", "n_rows", "mae", "rmse"]
    print(metrics.loc[metrics["scope"].eq("overall"), columns].to_string(
        index=False, float_format="{:.2f}".format
    ))
    print("\n定版回归典型误差（预测减实测，单位为人次）")
    print(cases.to_string(index=False, float_format="{:.2f}".format))


if __name__ == "__main__":
    main()
