"""Prepare samples and labels for next-day high-traffic alerts."""

import argparse
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "回归建模"))

from 回归公共模块 import (
    GROUP_FIELDS,
    GROUPS,
    HIGH_TRAFFIC_PERCENTILE,
    HISTORY_FIELDS,
    HISTORY_PATH,
    ROOT,
    TRAFFIC_PATH,
    group_percentile,
    prepare_train_validation,
    publish_artifact,
)

TRAIN_START = pd.Timestamp("2024-01-01")
OUTPUT_DIR = ROOT / "docs" / "预警建模"
THRESHOLD_FILE = "高客流人数阈值（第八十百分位）.csv"
QUANTILE_FIELD = f"training_q{HIGH_TRAFFIC_PERCENTILE}"


def source_hashes():
    return {path.name: sha256(path.read_bytes()).hexdigest() for path in (TRAFFIC_PATH, HISTORY_PATH)}


def label_samples(rows, thresholds):
    labeled = rows.join(
        thresholds.set_index(GROUP_FIELDS)["min_high_passengers"],
        on=GROUP_FIELDS,
        validate="many_to_one",
    )
    labeled["actual_high"] = labeled["passengers"].ge(labeled["min_high_passengers"])
    return labeled


def prepare_alert_samples(percentile=HIGH_TRAFFIC_PERCENTILE):
    """Return the samples and the six P80 passenger thresholds."""
    if percentile != HIGH_TRAFFIC_PERCENTILE:
        raise ValueError(f"The high-traffic percentile is fixed at {HIGH_TRAFFIC_PERCENTILE}.")

    training, validation = prepare_train_validation()
    training = training.loc[training["date"].ge(TRAIN_START)]

    thresholds = pd.DataFrame(GROUPS, columns=GROUP_FIELDS)
    thresholds[QUANTILE_FIELD] = group_percentile(training, thresholds, HIGH_TRAFFIC_PERCENTILE / 100)
    thresholds["min_high_passengers"] = np.ceil(thresholds[QUANTILE_FIELD]).astype("int64")
    training = label_samples(training, thresholds)
    validation = label_samples(validation, thresholds)
    if validation[HISTORY_FIELDS].isna().to_numpy().any():
        raise ValueError("Validation rows require the complete historical window.")

    fitting = training.dropna(subset=[*HISTORY_FIELDS, "rain_high"]).copy()
    if fitting["actual_high"].nunique() != 2:
        raise ValueError("The common fitting sample must contain both traffic labels.")
    return training, fitting, validation, thresholds


def write_threshold_summary(output_dir, thresholds, training, validation):
    fields = [*GROUP_FIELDS, QUANTILE_FIELD, "min_high_passengers"]
    summary = thresholds[fields].set_index(GROUP_FIELDS)
    for period, rows in (("training", training), ("validation", validation)):
        counts = rows.groupby(GROUP_FIELDS)["actual_high"].agg(rows="size", high="sum")
        counts = counts.reindex(summary.index, fill_value=0)
        summary = summary.join(counts.add_prefix(f"{period}_"))

    output_dir.mkdir(parents=True, exist_ok=True)
    result = output_dir / THRESHOLD_FILE
    with TemporaryDirectory() as temporary:
        staged = Path(temporary) / result.name
        summary.reset_index().to_csv(staged, index=False, lineterminator="\n")
        publish_artifact(staged, output_dir)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--percentile", type=int, choices=(HIGH_TRAFFIC_PERCENTILE,),
                        default=HIGH_TRAFFIC_PERCENTILE)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()

    training, fitting, validation, thresholds = prepare_alert_samples(args.percentile)
    result = write_threshold_summary(args.output_dir, thresholds, training, validation)
    print(f"P{args.percentile} high-traffic definition")
    for name, rows in (("Training", training), ("Common fit", fitting), ("Validation", validation)):
        print(f"{name} has {rows['date'].nunique()} days, {len(rows):,} records "
              f"and {rows['actual_high'].sum():,} high-traffic records")
    weekday_counts = fitting.groupby([*GROUP_FIELDS, "weekday"])["actual_high"].sum()
    print(f"{weekday_counts.eq(0).sum()} of {len(weekday_counts)} fitting groups by weekday "
          "have zero high-traffic records")
    print(f"Wrote {result}")


if __name__ == "__main__":
    main()
