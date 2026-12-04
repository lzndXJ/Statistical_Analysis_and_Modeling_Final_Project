"""读取原始预警基线的锁定参数并校验数据版本。"""

import json
import sys
from hashlib import sha256
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "预警建模"))

import 朴素贝叶斯分类
import 降雨预报逻辑回归
from 高客流预警 import source_hashes
from build_holidays import calendar_csv
from 回归公共模块 import ROOT, TEST_END, TRAIN_END, VALIDATION_END
from 逻辑回归公共模块 import predict_from_parameters as logistic_scores
from 预警优化公共模块 import CALENDAR_PATH

CLASSIFICATION_OUTPUT = ROOT / "docs" / "最终评估" / "分类四方案最终对照"
PARAMETERS_PATH = CLASSIFICATION_OUTPUT / "原始预警基线参数.json"
PREDICTORS = {
    朴素贝叶斯分类.SCHEME: 朴素贝叶斯分类.predict_from_parameters,
    降雨预报逻辑回归.SCHEME: logistic_scores,
}


def read_frozen_parameters():
    settings = json.loads(PARAMETERS_PATH.read_text(encoding="utf-8"))
    if source_hashes() != settings["input_sha256"]:
        raise ValueError("客流输入与保存预警模型时的校验值不同。")
    if (settings["training_end"] != TRAIN_END.date().isoformat()
            or settings["validation_end"] != VALIDATION_END.date().isoformat()):
        raise ValueError("已保存参数的训练和验证截止日与项目切分不一致。")

    # Validate the extension, then match the frozen prefix with its original line endings.
    calendar = CALENDAR_PATH.read_text(encoding="utf-8")
    lines = calendar.splitlines(keepends=True)
    next_date = (TEST_END + pd.Timedelta(days=1)).date().isoformat()
    if calendar != calendar_csv() or not lines[-1].startswith(f"{next_date},"):
        raise ValueError(f"请用日历生成脚本生成包含 {next_date} 的日历。")
    frozen_prefix = "".join(lines[:-1])
    prefixes = (frozen_prefix, frozen_prefix.replace("\n", "\r\n"))
    if not any(sha256(prefix.encode("utf-8")).hexdigest() == settings["holiday_calendar_sha256"]
               for prefix in prefixes):
        raise ValueError("日历原有区间与保存预警模型时的校验值不同。")
    return settings
