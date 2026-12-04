"""导出固定测试期的定版客流预测与高客流预警。"""

import argparse
from pathlib import Path

import pandas as pd
from threadpoolctl import threadpool_limits

import 分类四方案最终对照 as classification
from 四方案对照 import MODELS
from 回归公共模块 import KEY, ROOT, prepare_train_test
from 回归测试评估 import PREDICTION, SELECTED
from 高客流预警 import label_samples
from 预警评价 import prediction_table, write_outputs


OUTPUT_DIR = ROOT / "docs" / "最终评估"
DAILY_FILE = "测试期逐日结果.csv"


def build_results():
    original, references, guide, frozen = classification.load_selection(classification.OUTPUT)
    training, test = prepare_train_test()
    predict, source_field = MODELS[SELECTED]
    regression = predict(training, test).rename(columns={source_field: PREDICTION})

    thresholds = pd.DataFrame(original["passenger_thresholds"])
    labeled = label_samples(test, thresholds)
    with threadpool_limits(limits=1):
        scored = classification.score_period(original, references, guide, frozen["model"], labeled, "测试期")
    run, cutoff = next((run, cutoff) for run, cutoff in scored if run.scheme == classification.BAYES_SCHEME)
    alerts = prediction_table(labeled, run, cutoff)

    shared = [*KEY, "actual_passengers"]
    alert_fields = ["min_high_passengers", "actual_high", "probability", "alert_threshold", "alert"]
    daily = regression[[*shared, PREDICTION]].merge(
        alerts[[*shared, *alert_fields]], on=shared, validate="one_to_one", sort=True,
    )
    if len(daily) != len(test) or daily.duplicated(KEY).any() or daily.isna().to_numpy().any():
        raise ValueError("两项定版预测须按目标日、口岸、方向及实测人次完整对齐。")
    if classification.dependency_snapshot()[2] != frozen["fingerprints"]:
        raise ValueError("导出期间输入数据或模型参数发生变化。")
    return daily


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR, help="逐日 CSV 输出目录")
    args = parser.parse_args()
    daily = build_results()
    write_outputs(args.output_dir, {DAILY_FILE: daily})
    print(f"已保存 {args.output_dir / DAILY_FILE}，共 {daily['date'].nunique()} 天、{len(daily)} 条。")


if __name__ == "__main__":
    main()
