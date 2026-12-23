"""四种回归方案的参数保存、读取和同样本比较。"""

import 历史客流回归
import 节假日回归
import 降雨预报回归
import 星期交互降雨回归
from 公共模块.文件读写 import REG_MODELS, load, save, source_hashes
from 公共模块.数据与特征 import fitting_sample
from 公共模块.项目配置 import TRAIN_END
from 回归公共模块 import prediction_frame, score_predictions

BASELINE = "linear_weekday_rain"
SELECTED = "linear_weekday_rain_corrected"
MODELS = {
    "linear_history": 历史客流回归,
    "linear_holiday": 节假日回归,
    "linear_rain": 降雨预报回归,
    BASELINE: 星期交互降雨回归,
}


def train_models(training):
    common = {
        "training_end": TRAIN_END.isoformat(),
        "fitting_rows": len(fitting_sample(training)),
        "input_sha256": source_hashes(),
    }
    for method in MODELS.values():
        save(REG_MODELS, method.SCHEME + ".json", {
            **common, "scheme": method.SCHEME, "parameters": method.fit(training),
        })


def load_parameters(method, hashes=None):
    model = load(REG_MODELS, method.SCHEME + ".json")
    if model["scheme"] != method.SCHEME:
        raise ValueError(f"{method.SCHEME} 参数与方案名称不一致")
    if model["input_sha256"] != (hashes if hashes is not None else source_hashes()):
        raise ValueError(f"{method.SCHEME} 参数与输入数据版本不一致")
    return model["parameters"]


def load_models():
    hashes = source_hashes()
    return {key: load_parameters(method, hashes) for key, method in MODELS.items()}


def compare(training, validation, *, parameters=None, include_correction=False, extra_masks=None):
    """AIC 分析可在内存中拟合，正式验证与测试使用已保存的参数。"""
    predictions = prediction_frame(validation)
    rows = validation.drop(columns="passengers")
    prediction_fields = {}
    for key, method in MODELS.items():
        params = method.fit(training) if parameters is None else parameters[key]
        options = {"corrected": False} if key == BASELINE else {}
        field = f"pred_{key}"
        predictions[field] = method.predict_from_parameters(rows, params, **options)
        prediction_fields[key] = field
        if key == BASELINE and include_correction:
            corrected = f"pred_{SELECTED}"
            predictions[corrected] = method.predict_from_parameters(rows, params)
            prediction_fields[SELECTED] = corrected

    metrics = score_predictions(
        training, validation, predictions, prediction_fields=prediction_fields,
        include_holiday_union=True, extra_masks=extra_masks,
    )
    return predictions, metrics
