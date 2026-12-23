"""离散贝叶斯网络，爬山搜索结构，按验证期 F₂ 锁定预警门槛。"""
from functools import cache
from graphlib import CycleError, TopologicalSorter
from itertools import permutations

import numpy as np
import pandas as pd
from scipy.special import expit, xlogy

from 公共模块.项目配置 import DIRECTION_LEVELS, GROUPS, GROUP_FIELDS, HISTORY_FIELDS, POINTS, PSR_LEVELS

SCHEME = "贝叶斯网络"
TARGET = "actual_high"
STATES = {
    "control_point": len(POINTS), "direction": len(DIRECTION_LEVELS),
    "weekday": 7, "holiday": 5, "rain": len(PSR_LEVELS),
    "lag_2": 4, "lag_7": 4, "mean_d2_d8": 4, TARGET: 2,
}
MAX_PARENTS = 3


def features(rows, cutoffs, *, require_rain=True):
    """仅使用预报时已知的字段。三个历史量分别按各口岸方向的训练四分位数分档。"""
    groups = pd.MultiIndex.from_frame(rows[GROUP_FIELDS])
    group_index = pd.MultiIndex.from_tuples(GROUPS).get_indexer(groups)
    if (group_index < 0).any() or rows[HISTORY_FIELDS].isna().any().any():
        raise ValueError("需要已知口岸方向和完整的 D−8 至 D−2 历史客流")
    # 普通日、香港假期、内地假期、两地假期、内地补班。
    holiday = rows["hk_holiday"] + 2 * rows["mainland_holiday"]
    result = {
        "control_point": group_index // len(DIRECTION_LEVELS),
        "direction": group_index % len(DIRECTION_LEVELS),
        "weekday": rows["weekday"].to_numpy(dtype=int) - 1,
        "holiday": holiday.mask(rows["mainland_makeup_workday"].eq(1), 4).to_numpy(dtype=int),
    }
    if require_rain:
        result["rain"] = pd.Categorical(rows["forecast_psr"], categories=PSR_LEVELS).codes.astype(int)
        if (result["rain"] < 0).any():
            raise ValueError("本方案要求有五档之一的前一天降雨概率预报")
    for field in HISTORY_FIELDS:
        bounds = np.asarray(cutoffs[field])[group_index]
        result[field] = (rows[field].to_numpy()[:, None] >= bounds).sum(axis=1)
    return result


def counts(data, node, parents):
    """最后一维为当前节点，其余维度为父节点。保留未出现过的组合。"""
    fields = (*parents, node)
    shape = tuple(STATES[key] for key in fields)
    indices = np.ravel_multi_index(tuple(data[key] for key in fields), shape)
    return np.bincount(indices, minlength=np.prod(shape)).reshape(shape)


def neighbors(graph):
    """一次加边、删边或反向。用拓扑排序排除有环的候选。"""
    for a, b in permutations(graph, 2):
        if a in graph[b]:
            removed = {**graph, b: tuple(p for p in graph[b] if p != a)}
            yield removed
            if len(graph[a]) >= MAX_PARENTS:
                continue
            candidate = {**removed, a: tuple(sorted((*graph[a], b)))}
        elif b not in graph[a] and len(graph[b]) < MAX_PARENTS:
            candidate = {**graph, b: tuple(sorted((*graph[b], a)))}
        else:
            continue
        try:
            TopologicalSorter(candidate).prepare()
        except CycleError:
            continue
        yield candidate


def hill_climb(data):
    """最大化 log L − k log(n)/2，与最小化通常定义的 BIC 等价。"""
    @cache
    def local_score(node, parents):
        table = counts(data, node, parents)
        totals = table.sum(axis=-1, keepdims=True)
        likelihood = xlogy(table, table / np.maximum(totals, 1)).sum()
        parameters = totals.size * (STATES[node] - 1)
        return float(likelihood - 0.5 * parameters * np.log(len(data[node])))

    def score(graph):
        return sum(local_score(node, parents) for node, parents in graph.items())

    graph = {node: () for node in STATES}
    trace = [score(graph)]
    while True:
        best = max(neighbors(graph), key=score, default=graph)
        value = score(best)
        if value <= trace[-1] + 1e-8:
            return graph, trace
        graph = best
        trace.append(value)


def fit(fitting):
    quantiles = fitting.groupby(GROUP_FIELDS)[HISTORY_FIELDS].quantile([.25, .5, .75])
    cuts = quantiles.unstack().reindex(pd.MultiIndex.from_tuples(GROUPS))
    if cuts.isna().any().any():
        raise ValueError("六个口岸方向均需有训练数据")
    cutoffs = {key: cuts[key].to_numpy().tolist() for key in HISTORY_FIELDS}
    data = features(fitting, cutoffs)
    data[TARGET] = fitting[TARGET].to_numpy(dtype=int)
    graph, scores = hill_climb(data)
    tables = {}
    for node, parents in graph.items():
        # 只在估计条件概率时加一平滑，结构评分仍用原始频数。
        freq = counts(data, node, parents) + 1
        tables[node] = (freq / freq.sum(axis=-1, keepdims=True)).tolist()
    return {"parents": graph, "cutoffs": cutoffs, "tables": tables,
            "bic": [-2 * score for score in scores]}


def predict_from_parameters(rows, model):
    """对高、非高两种状态归一化。无关因子抵消，避免相同证据因舍入被拆开。"""
    factors = {key: (*parents, key) for key, parents in model["parents"].items()
               if key == TARGET or TARGET in parents}
    need_rain = any("rain" in fields for fields in factors.values())
    inputs = features(rows, model["cutoffs"], require_rain=need_rain)
    log_joint = np.zeros((2, len(rows)))
    for node, fields in factors.items():
        table = np.asarray(model["tables"][node])
        for label in (0, 1):
            index = tuple(label if key == TARGET else inputs[key] for key in fields)
            log_joint[label] += np.log(table[index])
    return expit(log_joint[1] - log_joint[0])
