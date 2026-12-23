"""在共同拟合样本上训练四种预警模型，验证期确定各自的预警门槛。"""

import numpy as np
import pandas as pd

import 朴素贝叶斯
import 逻辑回归
import 贝叶斯网络
import 误差分布概率模型
from 公共模块.文件读写 import CLS, CLS_MODELS, load, save, source_hashes
from 公共模块.数据与特征 import label_samples, prepare_train_test
from 公共模块.项目配置 import HIGH_TRAFFIC_PERCENTILE, TRAIN_END, VALIDATION_END
from 高客流标签 import THRESHOLD_FILE, prepare_alert_samples
from 预警门槛选择 import AlertScores, best_f2_threshold, grouped_metrics

SCHEMES = (朴素贝叶斯, 逻辑回归, 贝叶斯网络, 误差分布概率模型)
SELECTED = 误差分布概率模型.SCHEME
LABELS = ["passengers", "actual_high"]


def train():
    training, fitting, validation, thresholds = prepare_alert_samples()
    inputs = validation.drop(columns=LABELS)
    save(CLS, THRESHOLD_FILE, thresholds)
    common = {
        "input_sha256": source_hashes(),
        "training_end": TRAIN_END.isoformat(), "validation_end": VALIDATION_END.isoformat(),
        "fitting_rows": len(fitting), "validation_rows": len(validation),
        "passenger_thresholds": thresholds.to_dict("records"),
    }
    for method in SCHEMES:
        if method in (朴素贝叶斯, 逻辑回归):
            scores, params = method.predict(training, fitting, inputs)
        else:
            params = method.fit(fitting)
            scores = method.predict_from_parameters(inputs, params)
        cutoff = best_f2_threshold(validation.actual_high, scores)
        save(CLS_MODELS, method.SCHEME + ".json", dict(common, scheme=method.SCHEME,
             parameters=params, alert_threshold=cutoff))
    rows, runs = validation_predictions()
    save(CLS, "分类验证指标.csv", metrics(rows, runs, "验证期"))


def score(rows):
    """实际客流只在评分之后用于计算评价指标。"""
    runs, thresholds = [], None
    hashes = source_hashes()
    for method in SCHEMES:
        model = load(CLS_MODELS, method.SCHEME + ".json")
        if model["scheme"] != method.SCHEME:
            raise ValueError(f"{method.SCHEME} 参数与方案名称不一致")
        if model["input_sha256"] != hashes:
            raise ValueError("模型与输入数据版本不一致")
        if thresholds is None:
            thresholds = model["passenger_thresholds"]
            labeled = label_samples(rows, pd.DataFrame(thresholds))
            inputs = labeled.drop(columns=LABELS)
        if thresholds != model["passenger_thresholds"]:
            raise ValueError("各模型的人数阈值不一致")
        prob = method.predict_from_parameters(inputs, model["parameters"])
        if not np.all((prob >= 0) & (prob <= 1)):
            raise ValueError("概率超出范围")
        runs.append((AlertScores(HIGH_TRAFFIC_PERCENTILE, method.SCHEME, prob),
                     model["alert_threshold"]))
    return labeled, runs


def validation_predictions():
    validation = prepare_alert_samples()[2].drop(columns=["min_high_passengers", "actual_high"])
    return score(validation)


def test_predictions():
    return score(prepare_train_test()[1])


def metrics(rows, runs, period):
    stage = "验证期锁定门槛"
    return pd.DataFrame([
        dict(period=period, **row) for run, cutoff in runs
        for row in grouped_metrics(rows, run, cutoff, stage=stage)
    ])
