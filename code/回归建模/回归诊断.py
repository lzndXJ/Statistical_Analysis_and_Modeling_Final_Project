"""比较历史变量的线性重合程度与逐项移除后的验证误差。"""

import numpy as np
import pandas as pd

from 公共模块.数据与特征 import fitting_sample
from 公共模块.项目配置 import HISTORY_FIELDS
from 回归公共模块 import fit_regression, predict_regression
from 星期交互降雨回归 import design_matrix
from 回归系数检验 import LABELS


def collinearity(training, validation):
    sample = fitting_sample(training)
    history = sample[HISTORY_FIELDS]
    sample[HISTORY_FIELDS] = (history - history.mean()) / history.std()
    design = np.column_stack([design_matrix(sample), sample.rain_high])
    rows = []
    for field in HISTORY_FIELDS:
        x = sample[field].to_numpy()
        index, = np.flatnonzero((design == x[:, None]).all(axis=0))
        other = np.delete(design, index, axis=1)
        residual = x - other @ np.linalg.lstsq(other, x, rcond=None)[0]
        vif = np.var(x) / np.var(residual)

        def reduced(data):
            return np.delete(design_matrix(data), index, axis=1)

        params = fit_regression(training, reduced, include_rain=True)
        pred = predict_regression(validation, params, reduced)
        rows.append({"变量": LABELS[field], "VIF": vif,
                     **{LABELS[k]: history.corr().loc[field, k] for k in HISTORY_FIELDS},
                     "去掉该项后的验证MAE": (validation.passengers - pred).abs().mean()})
    return pd.DataFrame(rows)
