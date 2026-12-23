"""训练期的口岸方向 × 星期几双因素分析，以及次日显著降雨概率分档比较。"""

import itertools

import numpy as np
import pandas as pd
from scipy.linalg import helmert
from scipy.stats import f, f_oneway
from statsmodels.regression.linear_model import OLS
from statsmodels.stats.multitest import multipletests
from 公共模块.文件读写 import EDA, save
from 公共模块.数据与特征 import (
    fitting_sample, label_samples, ordinary_day_mask, passenger_thresholds, prepare_data,
)
from 公共模块.项目配置 import (
    DIRECTION_NAMES, GROUPS, GROUP_FIELDS, HOLIDAY_FLAGS, PORT_NAMES, PSR_CODES, PSR_NAMES,
    TRAIN_END,
)


LEVELS = tuple(PSR_NAMES.values())
CUTS = [cut for m in range(1, len(LEVELS))
        for cut in itertools.combinations(range(1, len(LEVELS)), m)]


def samples():
    raw = prepare_data(end_date=TRAIN_END)
    train = label_samples(fitting_sample(raw), passenger_thresholds(raw))
    train["relative"] = train.passengers / train.min_high_passengers
    by_day = train.groupby("date")
    shared = ["forecast_psr", "weekday", *HOLIDAY_FLAGS]
    if not by_day[shared].nunique().eq(1).all().all():
        raise ValueError("同日的预报或日历字段不一致")
    daily = by_day[shared].first()
    daily["n"] = by_day.size()
    daily["y"] = 100 * by_day.relative.mean()
    daily["level"] = daily.forecast_psr.map(PSR_CODES)
    ordinary = train.loc[ordinary_day_mask(train)].copy()
    ordinary["g"] = pd.MultiIndex.from_tuples(GROUPS).get_indexer(
        pd.MultiIndex.from_frame(ordinary[GROUP_FIELDS])
    )
    if (ordinary.g < 0).any() or daily.level.isna().any():
        raise ValueError("未知口岸方向或降雨预报等级")
    return ordinary, daily


def weekday_means(data):
    result = data.groupby(["g", "weekday"]).passengers.agg(["size", "mean", "std"]).reset_index()
    result["口岸"] = [PORT_NAMES[GROUPS[i][0]] for i in result.g]
    result["方向"] = [DIRECTION_NAMES[GROUPS[i][1]] for i in result.g]
    result["星期"] = ["周" + "一二三四五六日"[i - 1] for i in result.weekday]
    return result[["口岸", "方向", "星期", "size", "mean", "std"]].rename(
        columns={"size": "天数", "mean": "日均人次", "std": "人次标准差"}
    )


def two_way(data):
    # 每个方向与星期组合有自己的均值。两项主效应对另一因素的水平等权平均。
    a, b = len(GROUPS), 7
    x = np.eye(a * b)[data.g * b + data.weekday - 1]
    fit = OLS(data.passengers.to_numpy(), x).fit()
    constraints = {
        "口岸方向": np.kron(helmert(a), np.ones((1, b)) / b),
        "星期几": np.kron(np.ones((1, a)) / a, helmert(b)),
        "口岸方向×星期几": np.kron(helmert(a), helmert(b)),
    }
    df = int(fit.df_resid)
    rows = []
    for effect, r in constraints.items():
        # III 型平方和是对完整模型施加该组均值约束后增加的残差平方和。
        q = len(r)
        delta = r @ fit.params
        ss = delta @ np.linalg.solve(r @ fit.normalized_cov_params @ r.T, delta)
        stat = ss / q / fit.mse_resid
        rows.append({
            "效应": effect, "日期数": data.date.nunique(), "记录数": len(data),
            "效应df": q, "残差df": df, "III型平方和": ss, "效应均方": ss / q,
            "残差平方和": fit.ssr, "残差均方": fit.mse_resid, "偏η²": ss / (ss + fit.ssr),
            "F": stat, "F临界值(5%)": f.isf(.05, q, df), "F原始p": f.sf(stat, q, df),
        })
    return adjusted(rows)


def adjusted(rows):
    table = pd.DataFrame(rows)
    table["F校正p"] = multipletests(table["F原始p"], method="holm")[1]
    for col in ("F原始p", "F校正p"):
        table[col] = table[col].map(lambda p: "<1e-300" if p < 1e-300 else f"{p:.12g}")
    return table


def compare(d):
    out = []
    for cut in CUTS:
        # 切点 3 指第 3 个原始档位之后划界
        group = pd.Series(np.digitize(d.level, cut), index=d.index)
        samples = [g.y.to_numpy() for _, g in d.groupby(group)]
        k = len(samples)
        n = len(d)
        edges = (0, *cut, len(LEVELS))
        labels = ["、".join(LEVELS[i:j]) for i, j in zip(edges, edges[1:])]
        ssb = sum(len(a) * (a.mean() - d.y.mean())**2 for a in samples)
        ssw = sum(((a - a.mean())**2).sum() for a in samples)
        F, p = f_oneway(*samples)
        assert np.isclose(F, (ssb / (k - 1)) / (ssw / (n - k)))
        out.append({
            "切点": "".join(map(str, cut)), "预报分组": " / ".join(labels), "天数": n,
            "各组天数": "、".join(str(len(a)) for a in samples),
            "各组均值(%)": "、".join(f"{a.mean():.6f}" for a in samples),
            "组间df": k - 1, "组内df": n - k, "组间平方和": ssb, "组内平方和": ssw,
            "组间均方": ssb / (k - 1), "组内均方": ssw / (n - k), "η²": ssb / (ssb + ssw),
            "F": F, "F临界值(5%)": f.isf(.05, k - 1, n - k), "F原始p": p,
        })
    return adjusted(out)


def main():
    ordinary, daily = samples()
    save(EDA, "双因素方差分析.csv", two_way(ordinary))
    save(EDA, "各方向星期均值.csv", weekday_means(ordinary))
    save(EDA, "降雨分档比较.csv", compare(daily))
