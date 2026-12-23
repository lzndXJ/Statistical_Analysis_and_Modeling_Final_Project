"""训练、验证与测试分开执行。两项任务的逐日结果按日期和口岸方向对齐。"""

import numpy as np
import pandas as pd

import 回归模型选择
import 回归系数检验
import 星期交互降雨回归 as regression
import 分类模型对照 as alerts
from 公共模块.文件读写 import CLS, EVAL, HISTORY_PATH, REG, save
from 公共模块.数据与特征 import inner_validation_mask, prepare_train_test, prepare_train_validation
from 公共模块.项目配置 import GROUP_FIELDS, KEY
from 回归诊断 import collinearity
from 回归模型测试 import evaluate
from 回归模型对照 import BASELINE, SELECTED, compare, load_models, load_parameters, train_models
from 预警门槛选择 import best_f2_threshold, measure

DAILY_FILE = "测试期逐日结果.csv"


def check_history(rows):
    # 按完整日历重算，避免将剔除记录后的上一行当作前一自然日。
    panel = pd.read_csv(HISTORY_PATH, parse_dates=["date"]).pivot(
        index="date", columns=GROUP_FIELDS, values="passengers"
    ).asfreq("D")
    keys = pd.MultiIndex.from_frame(rows[KEY])
    for field, values in (
        ("lag_2", panel.shift(2)), ("lag_7", panel.shift(7)),
        ("mean_d2_d8", panel.shift(2).rolling(7).mean()),
    ):
        reference = values.stack(GROUP_FIELDS, future_stack=True).reindex(keys)
        np.testing.assert_allclose(rows[field], reference, rtol=0, atol=1e-9, equal_nan=True)


def monthly_results(daily):
    if daily.alert_threshold.nunique() != 1:
        raise ValueError("测试期预警门槛不一致。")
    records = []
    for month, part in daily.groupby(daily.date.dt.strftime("%Y-%m")):
        error = part.predicted_passengers - part.actual_passengers
        scores = measure(part, part.probability.to_numpy(), part.alert_threshold.iloc[0])
        np.testing.assert_array_equal(part.alert, part.probability >= part.alert_threshold)
        records.append(dict(
            month=month, mae=error.abs().mean(), rmse=np.sqrt((error**2).mean()),
            under=int(error.lt(0).sum()), mean_error=error.mean(), **scores,
        ))
    return pd.DataFrame(records)


def train_regression():
    training, validation = prepare_train_validation()
    train_models(training)
    metrics = evaluate(training, validation, load_models())
    save(REG, "回归验证指标.csv", metrics)
    save(REG, "模型选择比较.csv", 回归模型选择.review())
    for name, table in 回归系数检验.review().items():
        table["经典p"] = table["经典p"].map(lambda p: "<1e-300" if p < 1e-300 else f"{p:.12g}")
        save(REG, name, table)
    save(REG, "多重共线性检查.csv", collinearity(training, validation))
    print("回归验证 MAE", metrics.loc[metrics.scope == "overall", "mae"].round(2).tolist())


def build_results(rows, runs, params=None):
    if params is None:
        params = load_parameters(regression)
    run, cutoff = next(pair for pair in runs if pair[0].scheme == alerts.SELECTED)
    pred = regression.predict_from_parameters(rows.drop(columns=alerts.LABELS), params)
    daily = rows[KEY].assign(
        actual_passengers=rows.passengers, predicted_passengers=pred,
        min_high_passengers=rows.min_high_passengers, actual_high=rows.actual_high,
        probability=run.probabilities, alert_threshold=cutoff, alert=run.probabilities >= cutoff,
    )
    if daily.duplicated(KEY).any() or daily.isna().to_numpy().any():
        raise ValueError("逐日结果不完整或键重复")
    return daily.sort_values(KEY).reset_index(drop=True)


def compare_alerts(rows, runs, params):
    """同一批验证记录上，按人数线和按相同预警数量分别比较。"""
    prediction = regression.predict_from_parameters(rows.drop(columns=alerts.LABELS), params)
    ratio = prediction / rows.min_high_passengers.to_numpy()
    run, cutoff = next(pair for pair in runs if pair[0].scheme == alerts.SELECTED)
    count = (run.probabilities >= cutoff).sum()
    values, counts = np.unique(ratio, return_counts=True)
    levels = values[::-1][np.cumsum(counts[::-1]) <= count]
    bound = levels[-1] if levels.size else np.inf
    cases = (("预计人次达到人数线", ratio, 1.0),
             ("按预计人次与人数线之比排序", ratio, bound),
             (alerts.SELECTED, run.probabilities, cutoff))
    return pd.DataFrame([dict(scheme=name, cutoff=level, **measure(rows, score, level))
                         for name, score, level in cases])


def check_validation(parameters):
    rows, runs = alerts.validation_predictions()
    save(CLS, "预警规则验证对照.csv", compare_alerts(rows, runs, parameters[BASELINE]))
    inner = inner_validation_mask(rows)
    for run, cutoff in runs:
        for mask in (np.ones(len(rows), dtype=bool), inner):
            threshold = best_f2_threshold(rows.loc[mask, "actual_high"], run.probabilities[mask])
            np.testing.assert_allclose(threshold, cutoff, rtol=0, atol=1e-10)
    _, metrics = compare(prepare_train_validation()[0], rows.loc[inner], parameters=parameters)
    best = metrics.query("scope == 'overall'").sort_values("mae").iloc[0]
    if best.model != BASELINE:
        raise ValueError("验证期边界日期影响了回归方案排序")


def evaluate_test():
    parameters = load_models()
    check_validation(parameters)
    training, test = prepare_train_test()
    check_history(pd.concat([training, prepare_train_validation()[1], test]))
    metrics = evaluate(training, test, parameters)
    rows, runs = alerts.test_predictions()
    daily = build_results(rows, runs, parameters[BASELINE])
    scores = alerts.metrics(rows, runs, "测试期")
    err = daily.predicted_passengers - daily.actual_passengers
    overall = metrics.loc[(metrics.model == SELECTED) & (metrics.scope == "overall")].iloc[0]
    np.testing.assert_allclose([err.abs().mean(), np.sqrt((err**2).mean())],
                               [overall.mae, overall.rmse], rtol=0, atol=1e-7)
    save(EVAL, "回归测试指标.csv", metrics)
    save(EVAL, "分类测试指标.csv", scores)
    save(EVAL, DAILY_FILE, daily)
    save(EVAL, "分月表现.csv", monthly_results(daily))
    print(f"测试 {len(daily)} 条，MAE {overall.mae:.2f}，RMSE {overall.rmse:.2f}")
    print(scores.loc[scores.scope == "全部记录", ["scheme", "tp", "fp", "fn", "f1", "f2", "roc_auc"]]
          .to_string(index=False))
