"""以各方向训练期人数线构造高客流标签和分类样本。"""

from 公共模块.数据与特征 import fitting_sample, label_samples, passenger_thresholds, prepare_train_validation
from 公共模块.项目配置 import HIGH_TRAFFIC_PERCENTILE, HISTORY_FIELDS

THRESHOLD_FILE = "高客流人数阈值.csv"


def prepare_alert_samples(percentile=HIGH_TRAFFIC_PERCENTILE):
    """验证集沿用训练期人数线，拟合时只使用完整样本。"""
    if percentile != HIGH_TRAFFIC_PERCENTILE:
        raise ValueError(f"高客流分位数配置为 {HIGH_TRAFFIC_PERCENTILE}")

    training, validation = prepare_train_validation()
    thresholds = passenger_thresholds(training)
    training = label_samples(training, thresholds)
    validation = label_samples(validation, thresholds)
    if validation[HISTORY_FIELDS].isna().to_numpy().any():
        raise ValueError("验证样本需要完整的历史客流")
    fitting = fitting_sample(training)
    if fitting["actual_high"].nunique() != 2:
        raise ValueError("共同拟合样本必须包含两种客流标签")
    return training, fitting, validation, thresholds
