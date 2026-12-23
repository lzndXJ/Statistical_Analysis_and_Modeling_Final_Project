"""在训练期比较线性回归的 AIC，单独复核各候选模型的时间外误差。"""

from itertools import product
import numpy as np
import pandas as pd
from 公共模块.数据与特征 import additive_design_columns, fitting_sample, prepare_train_validation
from 公共模块.项目配置 import (
    BINARY_PSR_STARTS, HIGH_PSR_START, HISTORY_FIELDS, HOLIDAY_FLAGS, PSR_CODES, PSR_LEVELS, PSR_NAMES,
)
from 回归公共模块 import least_squares
from 回归模型对照 import compare

# 口岸方向与星期几始终保留。交互的 30 列一起开关。
OPTIONAL = [*HOLIDAY_FLAGS, *HISTORY_FIELDS, "交互"]
LABELS = ["香港假期", "内地放假", "内地补班", "D−2", "D−7", "七天均值", "方向×星期"]
BASE_RAIN = f"二档（{PSR_NAMES[HIGH_PSR_START]}起）"
RAIN = {
    "无降雨": (),
    **{f"二档（{PSR_NAMES[level]}起）": (PSR_CODES[level],) for level in BINARY_PSR_STARTS},
    "三档A": (2, 3),
    "三档B": (3, 4), "五档分类": tuple(range(1, len(PSR_LEVELS))), "五档有序": None,
}
ORIGINAL = {
    "历史客流回归": (tuple(HISTORY_FIELDS), "无降雨"),
    "节假日回归": (tuple(OPTIONAL[:-1]), "无降雨"),
    "降雨预报回归": (tuple(OPTIONAL[:-1]), BASE_RAIN),
    "星期交互降雨回归": (tuple(OPTIONAL), BASE_RAIN),
}
BASELINE = "星期交互降雨回归"


def features(data):
    _, groups, weekdays = additive_design_columns(data)
    blocks = {
        "基础": np.column_stack([np.ones(len(data)), *groups, *weekdays]),
        "交互": np.column_stack([g & w for g in groups for w in weekdays]),
        **{name: data[name].to_numpy() for name in HOLIDAY_FLAGS + HISTORY_FIELDS},
    }
    level = data.forecast_psr.map(PSR_CODES).to_numpy()
    for name, cuts in RAIN.items():
        if cuts is None:
            blocks[name] = level
        else:
            # 以最低组为参照，分档用虚拟变量，不要求每跨一档的变化相同。
            codes = np.digitize(level, cuts)
            blocks[name] = np.eye(len(cuts) + 1)[codes, 1:]
    return blocks


def matrix(blocks, spec):
    fields, rain = spec
    return np.column_stack([blocks["基础"], *(blocks[k] for k in fields), blocks[rain]])


def search(blocks, y):
    """按 R 的 AIC(lm(...)) 口径，截距包含在 p 内，误差方差另计一个参数。"""
    n = len(y)
    tss = np.sum((y - y.mean()) ** 2)
    rows = []
    for switches in product([False, True], repeat=len(OPTIONAL)):
        fields = tuple(name for name, keep in zip(OPTIONAL, switches) if keep)
        for rain in RAIN:
            spec = (fields, rain)
            x = matrix(blocks, spec)
            p = x.shape[1]
            residual = y - x @ least_squares(x, y)
            rss = residual @ residual
            loglik = -0.5 * n * (np.log(2 * np.pi) + 1 + np.log(rss / n))
            rows.append({
                "spec": spec, "降雨编码": rain, **dict(zip(LABELS, map(int, switches))),
                "训练记录": n, "回归系数数目": p, "AIC参数数目": p + 1,
                "训练RSS": rss, "残差标准误": np.sqrt(rss / (n - p)),
                "训练R²": 1 - rss / tss, "调整R²": 1 - rss / (n - p) / (tss / (n - 1)),
                "对数似然": loglik, "AIC": 2 * (p + 1) - 2 * loglik,
            })
    rank = pd.DataFrame(rows).sort_values("AIC", ignore_index=True)
    rank["ΔAIC"] = rank.AIC - rank.AIC.min()
    rank.insert(0, "AIC排名", rank.index + 1)
    return rank


def review():
    raw, valid = prepare_train_validation()
    train = fitting_sample(raw)
    center, scale = train[HISTORY_FIELDS].mean(), train[HISTORY_FIELDS].std()
    train[HISTORY_FIELDS] = (train[HISTORY_FIELDS] - center) / scale
    train_blocks = features(train)
    y = train.passengers.to_numpy(dtype=float)
    ranking = search(train_blocks, y)
    selected = dict(ORIGINAL)
    selected.update({f"降雨·{rain}": (tuple(OPTIONAL), rain)
                     for rain in RAIN if rain != BASE_RAIN})
    best = ranking.spec.iloc[0]
    if best not in selected.values():
        selected["训练AIC最低"] = best
    lookup = {row.pop("spec"): row for row in ranking.to_dict("records")}

    predictions, _ = compare(raw, valid)
    valid = valid.copy()
    valid[HISTORY_FIELDS] = (valid[HISTORY_FIELDS] - center) / scale
    valid_blocks = features(valid)
    actual = valid.passengers.to_numpy()
    missing = valid.rain_high.isna().to_numpy()
    reference = np.abs(predictions.pred_linear_weekday_rain.to_numpy() - actual)
    original_fields = dict(zip(ORIGINAL, [
        "pred_linear_history", "pred_linear_holiday", "pred_linear_rain", "pred_linear_weekday_rain",
    ]))
    results = []
    for name, spec in selected.items():
        x = matrix(train_blocks, spec)
        beta = least_squares(x, y)
        pred = matrix(valid_blocks, spec) @ beta
        if missing.any() and spec[1] != "无降雨":
            # 缺少预报时使用同一设计中去除预报列的回归方程。
            fallback = (spec[0], "无降雨")
            coef = least_squares(matrix(train_blocks, fallback), y)
            pred[missing] = matrix(valid_blocks, fallback)[missing] @ coef
        pred = np.maximum(0, pred)
        if name in original_fields:
            np.testing.assert_allclose(pred, predictions[original_fields[name]], atol=1e-6, rtol=0)
        err = pred - actual
        results.append({
            "方案": name, **lookup[spec], "验证记录": len(actual),
            "验证MAE": np.abs(err).mean(), "验证RMSE": np.sqrt(np.mean(err ** 2)),
            "相对星期交互模型MAE差": np.mean(np.abs(err) - reference),
        })
    return pd.DataFrame(results)
