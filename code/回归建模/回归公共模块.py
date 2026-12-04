"""Shared data preparation, least-squares fitting and validation for the traffic models."""

import argparse
import sys
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "数据准备"))

from clean_passenger import DIRECTIONS, POINTS, ROOT, publish_artifact
from clean_passenger import OUTPUT as HISTORY_PATH
from merge_traffic_calendar import OUTPUT as TRAFFIC_PATH
from merge_traffic_calendar import PSR_LEVELS

TRAIN_END = pd.Timestamp("2025-08-31")
VALIDATION_END = pd.Timestamp("2026-05-31")
TEST_START = pd.Timestamp("2026-06-01")
TEST_END = pd.Timestamp("2026-10-31")
GROUP_FIELDS = ["control_point", "direction"]
KEY = ["date", *GROUP_FIELDS]
DIRECTION_LEVELS = tuple(DIRECTIONS.values())
GROUPS = tuple(product(POINTS, DIRECTION_LEVELS))
HOLIDAY_FLAGS = ["hk_holiday", "mainland_holiday", "mainland_makeup_workday"]
CALENDAR_FLAGS = [*HOLIDAY_FLAGS, "is_weekend"]
HISTORY_FIELDS = ["lag_2", "lag_7", "mean_d2_d8"]
HIGH_PSR = ("Medium High", "High")
HIGH_TRAFFIC_PERCENTILE = 80
PREDICTION_FIELDS = {
    "linear": "pred_linear",
    "linear_rain": "pred_linear_rain",
}
OUTPUT_DIR = ROOT / "docs" / "回归建模"
COMPARISON_DIR = OUTPUT_DIR / "四方案对照"
FIGURE_DIR = ROOT / "docs" / "figures"


def read_counts(path, fields=(), *, count_field="passengers", end_date=VALIDATION_END):
    data = pd.read_csv(
        path, usecols=[*KEY, count_field, *fields], encoding="utf-8-sig",
        keep_default_na=False, na_values=[""],
    )
    dates = pd.to_datetime(data["date"], format="%Y-%m-%d", errors="coerce")
    if dates.isna().any() or not dates.dt.strftime("%Y-%m-%d").eq(data["date"]).all():
        raise ValueError(f"Expected YYYY-MM-DD dates in {path.name}")
    data["date"] = dates
    if end_date is not None:
        data = data.loc[data["date"].le(end_date)].copy()
    if (data.duplicated(KEY).any() or not data["control_point"].isin(POINTS).all()
            or not data["direction"].isin(DIRECTION_LEVELS).all()):
        raise ValueError(f"Invalid or duplicate date, port and direction keys in {path.name}")
    counts = pd.to_numeric(data[count_field], errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(counts).all() or (counts < 0).any() or (counts != np.floor(counts)).any():
        raise ValueError(f"Passenger counts must be nonnegative integers in {path.name}")
    data[count_field] = counts.astype("int64")
    return data


def read_analysis_table(*, end_date=VALIDATION_END):
    traffic = read_counts(TRAFFIC_PATH, [*CALENDAR_FLAGS, "forecast_psr"], end_date=end_date)
    if not traffic[CALENDAR_FLAGS].isin([0, 1]).to_numpy().all():
        raise ValueError("Calendar flags must be 0 or 1.")
    forecast = traffic["forecast_psr"].dropna()
    if not forecast.isin(PSR_LEVELS).all():
        raise ValueError("Unknown rainfall probability level.")
    return traffic.sort_values(KEY, ignore_index=True)


def prepare_data(*, end_date=VALIDATION_END):
    traffic = read_analysis_table(end_date=end_date)
    history = read_counts(HISTORY_PATH, end_date=end_date).set_index(KEY)["passengers"]
    actual = history.reindex(pd.MultiIndex.from_frame(traffic[KEY])).to_numpy()
    if not np.array_equal(actual, traffic["passengers"].to_numpy()):
        raise ValueError("Analysis-table passenger counts differ from the cleaned source.")

    # Match each historical count by its calendar date within the same port and direction.
    recent = {}
    for lag in range(2, 9):
        keys = pd.MultiIndex.from_arrays([
            traffic["date"] - pd.Timedelta(days=lag),
            traffic["control_point"],
            traffic["direction"],
        ])
        recent[lag] = history.reindex(keys).to_numpy()
    traffic["lag_2"] = recent[2]
    traffic["lag_7"] = recent[7]
    traffic["mean_d2_d8"] = np.column_stack(list(recent.values())).mean(axis=1)
    traffic["weekday"] = traffic["date"].dt.dayofweek + 1
    forecast = traffic["forecast_psr"]
    traffic["rain_high"] = forecast.isin(HIGH_PSR).astype(float).where(forecast.notna())
    return traffic


def ordinary_day_mask(data):
    return data[HOLIDAY_FLAGS].sum(axis=1).eq(0)


def additive_design_columns(data, *, include_holidays=True):
    # Treatment coding uses Lo Wu arrival and Monday as the reference levels.
    group_indicators = [
        data["control_point"].eq(point) & data["direction"].eq(direction)
        for point, direction in GROUPS[1:]
    ]
    weekday_indicators = [data["weekday"].eq(day) for day in range(2, 8)]
    numeric_fields = [*HOLIDAY_FLAGS, *HISTORY_FIELDS] if include_holidays else HISTORY_FIELDS
    numeric = data[numeric_fields].to_numpy(dtype=float)
    columns = [np.ones(len(data)), *group_indicators, *weekday_indicators, numeric]
    return columns, group_indicators, weekday_indicators


def additive_design_matrix(data, *, include_holidays=True):
    columns, _, _ = additive_design_columns(data, include_holidays=include_holidays)
    return np.column_stack(columns)


def least_squares(design, actual):
    coefficients, _, rank, _ = np.linalg.lstsq(design, actual, rcond=None)
    if rank != design.shape[1]:
        raise ValueError("The regression designs must have full column rank.")
    return coefficients


def prediction_frame(validation):
    predictions = validation[KEY].copy()
    predictions["actual_passengers"] = validation["passengers"]
    return predictions


def fit_and_predict_regressions(training, validation, design_matrix, *, include_rain=True):
    # Use the same training sample in all comparisons, including the no-rain models.
    shared = training.dropna(subset=[*HISTORY_FIELDS, "rain_high"]).copy()
    center = shared[HISTORY_FIELDS].mean()
    scale = shared[HISTORY_FIELDS].std(ddof=1)
    if not np.isfinite(scale).all() or scale.le(0).any():
        raise ValueError("Training history must have finite values and positive scales.")
    if validation[HISTORY_FIELDS].isna().to_numpy().any():
        raise ValueError("Validation rows require the complete historical window.")
    shared[HISTORY_FIELDS] = (shared[HISTORY_FIELDS] - center) / scale
    target = shared["passengers"].to_numpy()
    base_design = design_matrix(shared)
    linear_coefficients = least_squares(base_design, target)

    new_data = validation.copy()
    new_data[HISTORY_FIELDS] = (new_data[HISTORY_FIELDS] - center) / scale
    valid_design = design_matrix(new_data)
    estimates = {"pred_linear": np.maximum(0, valid_design @ linear_coefficients)}
    if include_rain:
        rain_design = np.column_stack([base_design, shared["rain_high"]])
        rain_coefficients = least_squares(rain_design, target)
        rain = estimates["pred_linear"].copy()
        available = new_data["rain_high"].notna().to_numpy()
        rain_design = np.column_stack([valid_design[available], new_data.loc[available, "rain_high"]])
        rain[available] = np.maximum(0, rain_design @ rain_coefficients)
        estimates["pred_linear_rain"] = rain
    if not all(np.isfinite(values).all() for values in estimates.values()):
        raise ValueError("All predictions must be finite.")

    predictions = prediction_frame(validation).assign(**estimates)
    return predictions, shared["date"].nunique(), len(shared)


def group_percentile(training, targets, probability):
    cutoffs = training.groupby(GROUP_FIELDS)["passengers"].quantile(probability).round(1)
    matched = cutoffs.reindex(pd.MultiIndex.from_frame(targets[GROUP_FIELDS]))
    if matched.isna().any():
        raise ValueError("Some port and direction pairs lack training percentiles.")
    return matched.to_numpy()


def score_predictions(
    training, validation, predictions, *, prediction_fields=PREDICTION_FIELDS,
    include_holiday_union=False,
):
    cutoff = group_percentile(training, validation, HIGH_TRAFFIC_PERCENTILE / 100)
    actual_high = validation["passengers"].to_numpy() >= np.ceil(cutoff)
    weekend = validation["is_weekend"].eq(1)
    ordinary = ordinary_day_mask(validation)
    hk_holiday = validation["hk_holiday"].eq(1)
    mainland_holiday = validation["mainland_holiday"].eq(1)
    masks = {
        "weekend": weekend,
        "ordinary_weekday": ordinary & ~weekend,
        "ordinary_weekend": ordinary & weekend,
        "hk_holiday": hk_holiday,
        "mainland_holiday": mainland_holiday,
        "both_holidays": hk_holiday & mainland_holiday,
        "mainland_makeup_workday": validation["mainland_makeup_workday"].eq(1),
        "psr_medium_high_or_high": validation["forecast_psr"].isin(HIGH_PSR),
    }
    if include_holiday_union:
        masks["either_holiday"] = hk_holiday | mainland_holiday
    scopes = [("overall", "", "", np.ones(len(validation), dtype=bool))]
    for point, direction in GROUPS:
        rows = validation["control_point"].eq(point) & validation["direction"].eq(direction)
        if rows.any():
            scopes.append(("port_direction", point, direction, rows.to_numpy()))
    scopes.extend((scope, "", "", rows.to_numpy()) for scope, rows in masks.items())

    errors = (
        predictions[list(prediction_fields.values())].to_numpy()
        - predictions["actual_passengers"].to_numpy()[:, None]
    )
    records = []
    for scope, point, direction, rows in scopes:
        n_days = validation.loc[rows, "date"].nunique()
        n_rows = rows.sum()
        n_actual_high = actual_high[rows].sum()
        for index, model in enumerate(prediction_fields):
            differences = errors[rows, index]
            records.append({
                "scope": scope,
                "control_point": point,
                "direction": direction,
                "model": model,
                "n_days": n_days,
                "n_rows": n_rows,
                "n_actual_high": n_actual_high,
                "mae": np.abs(differences).mean() if n_rows else np.nan,
                "rmse": np.sqrt(np.square(differences).mean()) if n_rows else np.nan,
            })
    return pd.DataFrame(records)


def read_validation_predictions(
    traffic, fields=tuple(PREDICTION_FIELDS.values()), *, prediction_dir=OUTPUT_DIR,
):
    """Match the saved predictions to the retained validation rows for plotting."""
    validation = traffic.loc[traffic["date"].gt(TRAIN_END)]
    predictions = read_counts(
        prediction_dir / "validation_predictions.csv", fields,
        count_field="actual_passengers", end_date=None,
    )
    if validation.empty or len(predictions) != len(validation):
        raise ValueError("Prediction keys differ from the current validation sample.")
    aligned = validation.merge(predictions, on=KEY, how="left", validate="one_to_one")
    if not aligned["actual_passengers"].eq(aligned["passengers"]).all():
        raise ValueError("Prediction keys or actual counts differ from the current validation sample.")
    if not np.isfinite(aligned[list(fields)].to_numpy(dtype=float)).all():
        raise ValueError("All saved predictions must be finite.")
    return aligned


def write_results(output, predictions, metrics):
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as staging:
        staged_predictions = Path(staging) / "validation_predictions.csv"
        staged_metrics = Path(staging) / "validation_metrics.csv"
        predictions.to_csv(staged_predictions, index=False, date_format="%Y-%m-%d",
                           float_format="%.15g", lineterminator="\n")
        metrics.to_csv(staged_metrics, index=False, float_format="%.15g", lineterminator="\n")
        publish_artifact(staged_predictions, output)
        publish_artifact(staged_metrics, output)


def prepare_train_validation():
    traffic = prepare_data()
    training = traffic.loc[traffic["date"].le(TRAIN_END)]
    validation = traffic.loc[traffic["date"].gt(TRAIN_END)]
    if validation.empty:
        raise ValueError("The analysis table has no retained validation records.")
    return training, validation


def prepare_train_test():
    """Load the original training rows and the fixed, complete Issue #14 test panel."""
    traffic = prepare_data(end_date=TEST_END)
    training = traffic.loc[traffic["date"].le(TRAIN_END)]
    test = traffic.loc[traffic["date"].between(TEST_START, TEST_END)]
    expected = pd.MultiIndex.from_tuples(
        [(day, *group) for day in pd.date_range(TEST_START, TEST_END) for group in GROUPS],
        names=KEY,
    )
    observed = pd.MultiIndex.from_frame(test[KEY])
    if len(observed) != len(expected) or not expected.difference(observed).empty:
        raise ValueError("Test coverage must include all six port directions on every target date.")
    if test[HISTORY_FIELDS].isna().to_numpy().any():
        raise ValueError("Test rows require the complete D-8 through D-2 passenger history.")
    return training, test


def run_single_model(predict, model, description, *, prediction_field=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--output-dir", type=Path,
                        help="Optional destination for the two validation CSVs.")
    args = parser.parse_args()

    training, validation = prepare_train_validation()
    if prediction_field is None:
        prediction_field = PREDICTION_FIELDS[model]
    predictions = predict(training, validation)[[*KEY, "actual_passengers", prediction_field]]
    metrics = score_predictions(
        training, validation, predictions, prediction_fields={model: prediction_field},
    )
    if args.output_dir is not None:
        write_results(args.output_dir, predictions, metrics)

    overall = metrics.loc[metrics["scope"].eq("overall"), ["model", "mae", "rmse"]]
    print(f"Validation: {validation['date'].nunique()} days / {len(validation)} rows")
    print(overall.to_string(index=False, float_format="{:.2f}".format))
