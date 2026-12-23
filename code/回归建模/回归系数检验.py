"""训练期回归系数的 t 检验与分组 F 检验。"""

import numpy as np
import pandas as pd
from statsmodels.regression.linear_model import OLS

from 公共模块.数据与特征 import fitting_sample, prepare_data
from 公共模块.项目配置 import (
    DIRECTION_NAMES, GROUPS, HIGH_PSR_LABEL, HISTORY_FIELDS, HOLIDAY_FLAGS, PORT_NAMES,
    TRAIN_END,
)
from 回归模型选择 import BASELINE, BASE_RAIN, ORIGINAL, features, matrix
from 星期交互降雨回归 import design_matrix

LABELS = {
    "hk_holiday": "香港公众假期", "mainland_holiday": "内地放假",
    "mainland_makeup_workday": "内地补班", "lag_2": "D−2 客流",
    "lag_7": "D−7 客流", "mean_d2_d8": "D−8 至 D−2 均值",
}
RAIN = {
    "无降雨": [], BASE_RAIN: [f"预报{HIGH_PSR_LABEL}"], "五档有序": ["预报每升一档"],
    "三档B": ["预报中高", "预报高"],
}
MODELS = {BASELINE: ORIGINAL[BASELINE]}


def terms(spec):
    """按 6.1 的设计矩阵顺序，列出每一项的类别和名称。"""
    fields, rain = spec
    groups = [PORT_NAMES[p] + DIRECTION_NAMES[d] for p, d in GROUPS[1:]]
    days = ["周" + day for day in "二三四五六日"]
    yield "截距", "截距"
    for group in groups:
        yield "口岸方向", group
    for day in days:
        yield "星期几", day
    for field in fields:
        if field == "交互":
            for group in groups:
                for day in days:
                    yield "交互", f"{group} × {day}"
        else:
            yield "日历" if field in HOLIDAY_FLAGS else "历史", LABELS[field]
    for term in RAIN[rain]:
        yield "预报", term


def coefficients(fit, labels, means, scales):
    bounds = fit.conf_int(alpha=.05)
    categories, names = zip(*labels)
    table = pd.DataFrame({
        "类别": categories, "变量": names, "系数": fit.params,
        "经典标准误": fit.bse, "经典t": fit.tvalues, "经典p": fit.pvalues,
        "经典95%下限": bounds[:, 0], "经典95%上限": bounds[:, 1],
    })
    # 只有三个历史字段做过标准化。换算值在其他回归列固定时成立。
    table["标准化前均值"] = table["变量"].map(means)
    table["标准化前标准差"] = table["变量"].map(scales)
    table["该历史列多1000人次的系数"] = table["系数"] * 1000 / table["标准化前标准差"]
    return table


def joint_tests(fit, labels):
    # 检验整个方向或星期变量时同时约束交互项，避免只检验参照日或参照方向。
    categories = np.array([category for category, _ in labels])
    tests = {
        "整体（除截距）": categories != "截距",
        "口岸方向（含相关交互）": np.isin(categories, ["口岸方向", "交互"]),
        "星期几（含相关交互）": np.isin(categories, ["星期几", "交互"]),
        "方向与星期交互": categories == "交互",
        "假期及补班": categories == "日历",
        "历史客流": categories == "历史",
        "降雨预报": categories == "预报",
    }
    rows = []
    for name, mask in tests.items():
        if not mask.any():
            continue
        r = np.eye(len(labels))[mask]
        classic = fit.f_test(r)
        rows.append({
            "检验范围": name, "约束数": len(r), "残差df": int(fit.df_resid),
            "经典F": classic.fvalue, "经典p": classic.pvalue,
        })
    return pd.DataFrame(rows)


def review():
    train = fitting_sample(prepare_data(end_date=TRAIN_END))
    history = train[HISTORY_FIELDS]
    means, scales = history.mean(), history.std(ddof=1)
    train[HISTORY_FIELDS] = (history - means) / scales
    means, scales = means.rename(index=LABELS), scales.rename(index=LABELS)
    blocks = features(train)
    detail, tests = [], []
    for name, spec in MODELS.items():
        x = matrix(blocks, spec)
        if name == BASELINE:
            np.testing.assert_array_equal(x, np.column_stack([design_matrix(train), train.rain_high]))
        fit = OLS(train.passengers.to_numpy(), x).fit()
        labels = list(terms(spec))
        if fit.model.rank != x.shape[1] or len(labels) != x.shape[1]:
            raise ValueError(f"{name} 的列名与设计矩阵不匹配，或设计矩阵不满秩")
        table = coefficients(fit, labels, means, scales)
        groups = joint_tests(fit, labels)
        table.insert(0, "模型", name)
        groups.insert(0, "模型", name)
        detail.append(table)
        tests.append(groups)
    return {
        "回归系数与显著性.csv": pd.concat(detail, ignore_index=True),
        "回归联合检验.csv": pd.concat(tests, ignore_index=True),
    }
