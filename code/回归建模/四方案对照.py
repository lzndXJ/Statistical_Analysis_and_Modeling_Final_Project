"""Compare four nested traffic regressions on the same validation records."""

import argparse
from pathlib import Path

import 历史客流回归
import 节假日回归
import 降雨预报回归
import 星期交互降雨回归
from 回归公共模块 import (
    COMPARISON_DIR,
    prediction_frame,
    prepare_train_validation,
    score_predictions,
    write_results,
)


MODELS = {
    "linear_history": (历史客流回归.predict, "pred_linear_history"),
    "linear_holiday": (节假日回归.predict, "pred_linear_holiday"),
    "linear_rain": (降雨预报回归.predict, "pred_linear_rain"),
    "linear_weekday_rain": (星期交互降雨回归.predict, "pred_linear_rain"),
}


def compare(training, validation):
    predictions = prediction_frame(validation)
    reference_columns = list(predictions.columns)
    prediction_fields = {}
    for model, (predict, source_field) in MODELS.items():
        model_predictions = predict(training, validation)
        if not model_predictions[reference_columns].equals(predictions[reference_columns]):
            raise ValueError(f"Validation keys or actual passenger counts differ for {model}.")
        field = f"pred_{model}"
        predictions[field] = model_predictions[source_field]
        prediction_fields[model] = field

    metrics = score_predictions(
        training, validation, predictions, prediction_fields=prediction_fields,
        include_holiday_union=True,
    )
    return predictions, metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=COMPARISON_DIR,
                        help="Destination for the four-model validation CSVs.")
    args = parser.parse_args()

    training, validation = prepare_train_validation()
    predictions, metrics = compare(training, validation)
    write_results(args.output_dir, predictions, metrics)

    overall = metrics.loc[metrics["scope"].eq("overall"), ["model", "mae", "rmse"]]
    print(f"Validation: {validation['date'].nunique()} days / {len(validation)} rows")
    print(overall.to_string(index=False, float_format="{:.2f}".format))


if __name__ == "__main__":
    main()
