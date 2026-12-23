"""在同一批验证或测试记录上比较四种回归与节前修正效果。"""

from 回归模型对照 import BASELINE, MODELS, SELECTED, compare
from 星期交互降雨回归 import preholiday_departures

MODEL_NAMES = {key: method.SCHEME for key, method in MODELS.items()}
MODEL_NAMES[SELECTED] = MODEL_NAMES[BASELINE] + "（节前修正）"
MODEL_NAMES[BASELINE] += "（修正前）"


def evaluate(training, rows, parameters):
    targets = preholiday_departures(rows)
    predictions, metrics = compare(
        training, rows, parameters=parameters, include_correction=True,
        extra_masks={"preholiday_departure": targets},
    )
    baseline = predictions[f"pred_{BASELINE}"]
    if not predictions.loc[~targets, f"pred_{SELECTED}"].equals(baseline.loc[~targets]):
        raise ValueError("节前修正改动了节前工作日出境以外的预测。")
    metrics.insert(4, "scheme", metrics["model"].map(MODEL_NAMES))
    return metrics
