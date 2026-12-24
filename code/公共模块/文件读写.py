"""项目目录、输入文件校验、表格和模型参数读写。"""

import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
PROCESSED = DATA / "processed"
HISTORY_PATH = PROCESSED / "passenger_daily.csv"
CALENDAR_PATH = PROCESSED / "holidays.csv"
WEATHER_PATH = PROCESSED / "weather_daily.csv"
TRAFFIC_PATH = PROCESSED / "traffic_calendar.csv"
RESULTS = DATA / "results"
REG = RESULTS / "回归模型"
CLS = RESULTS / "分类模型"
EDA = RESULTS / "探索分析"
EVAL = RESULTS / "模型评估"
FIG = ROOT / "figures"
REG_MODELS = DATA / "models" / "回归模型"
CLS_MODELS = DATA / "models" / "分类模型"


def sha256(payload):
    return hashlib.sha256(payload).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def publish_artifact(staged, output):
    # A replacement created in the output directory inherits its permissions.
    temporary = NamedTemporaryFile(dir=output, prefix=".artifact-", suffix=".tmp", delete=False)
    replacement = Path(temporary.name)
    try:
        with temporary:
            temporary.write(staged.read_bytes())
        replacement.replace(output / staged.name)
    finally:
        replacement.unlink(missing_ok=True)


def source_hashes():
    """对应模型所用的合表、未筛选历史客流和两地日历。"""
    return {p.name: sha256(p.read_bytes()) for p in (TRAFFIC_PATH, HISTORY_PATH, CALENDAR_PATH)}


def native(x):
    import numpy as np

    if isinstance(x, (np.ndarray, np.generic)):
        return x.tolist()
    raise TypeError(type(x).__name__)


def save(folder, name, data):
    # 数据清洗和日历核验仅需标准库，输出分析表时再加载 pandas。
    import pandas as pd

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    if isinstance(data, pd.DataFrame):
        data.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\n",
                    date_format="%Y-%m-%d")
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False,
                                   default=native) + "\n", encoding="utf-8", newline="\n")


def load(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))
