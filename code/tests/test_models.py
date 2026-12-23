"""固定历史样本上的时间边界、模型重载和指标一致性检查。"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import configure_paths

configure_paths()
import 分类模型对照 as alerts
import 星期交互降雨回归 as regression
from 公共模块.文件读写 import CLS_MODELS, EVAL, REG_MODELS, load
from 公共模块.数据与特征 import (
    fitting_sample, inner_validation_mask, label_samples, passenger_thresholds,
    prepare_train_test, prepare_train_validation, scenario_masks,
)
from 公共模块.项目配置 import GROUP_FIELDS, HIGH_PSR_SCOPE, KEY, SCENARIO_LABELS
from 回归模型对照 import BASELINE, MODELS, compare, load_models, load_parameters
from 综合评估 import DAILY_FILE, build_results, check_history
from 预警门槛选择 import best_f2_threshold


class TestModels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.limits = threadpool_limits(limits=1)
        cls.addClassCleanup(cls.limits.restore_original_limits)
        cls.train, cls.validation = prepare_train_validation()
        cls.test = prepare_train_test()[1]
        cls.rows, cls.runs = alerts.test_predictions()
        cls.daily = build_results(cls.rows, cls.runs)

    def test_dates_and_history(self):
        a, b, c = self.train, self.validation, self.test
        self.assertTrue(a.date.max() < b.date.min() < b.date.max() < c.date.min())
        self.assertEqual((len(a), len(b), len(c)), (3641, 1623, 918))
        self.assertTrue(c.groupby("date").size().eq(6).all())
        check_history(pd.concat([a, b, c]))

    def test_thresholds_from_training(self):
        p80 = self.train.groupby(KEY[1:]).passengers.quantile(.8).round(1)
        self.assertTrue(self.rows.min_high_passengers.eq(
            self.rows.join(np.ceil(p80).rename("expected"), on=KEY[1:]).expected).all())

    def test_relabel_validation_rows(self):
        # 边界复核会将已带有分类标签的验证记录再次用于回归评估。
        thresholds = passenger_thresholds(self.train)
        labeled = label_samples(self.validation, thresholds)
        inner = labeled.loc[inner_validation_mask(labeled)]
        self.assertEqual(len(inner), 1611)
        self.assertEqual(len(fitting_sample(self.train)), 3587)
        stale = inner.assign(min_high_passengers=-1, actual_high=False)
        pd.testing.assert_frame_equal(label_samples(stale, thresholds), inner)
        self.assertEqual(len(thresholds.drop_duplicates(GROUP_FIELDS)), 6)

    def test_shared_scenarios(self):
        masks = scenario_masks(self.test)
        self.assertEqual(set(masks), set(SCENARIO_LABELS))
        self.assertEqual(int(masks["ordinary_weekend"].sum()), 210)
        self.assertEqual(int(masks["either_holiday"].sum()), 90)
        pd.testing.assert_series_equal(masks[HIGH_PSR_SCOPE], self.test.rain_high.eq(1),
                                       check_names=False)

    def test_targets_not_used_in_prediction(self):
        hidden = self.test.assign(passengers=0)
        rows, runs = alerts.score(hidden)
        changed = build_results(rows, runs)
        self.assertFalse(changed.actual_high.any())
        for field in ("probability", "predicted_passengers", "alert"):
            np.testing.assert_array_equal(self.daily[field], changed[field])
        for (run, _), (masked, _) in zip(self.runs, runs, strict=True):
            np.testing.assert_array_equal(run.probabilities, masked.probabilities)

    def test_correction(self):
        x = self.test.drop(columns="passengers")
        before = regression.predict_baseline(self.train, x).pred_linear_rain
        model = load_parameters(regression)
        after = regression.predict_from_parameters(x, model)
        mask = regression.preholiday_departures(x)
        self.assertEqual((model["correction_count"], int(mask.sum())), (48, 12))
        np.testing.assert_allclose(after - before, mask * model["correction"], atol=1e-7)
        self.assertEqual(((after - self.test.passengers).abs()[mask] <
                          (before - self.test.passengers).abs()[mask]).sum(), 11)

    def test_parameter_files(self):
        self.assertFalse(list(REG_MODELS.parent.glob("*.json")))
        for folder, methods in ((REG_MODELS, MODELS.values()), (CLS_MODELS, alerts.SCHEMES)):
            expected = {method.SCHEME for method in methods}
            self.assertEqual(len(expected), 4)
            self.assertEqual({p.stem for p in folder.glob("*.json")}, expected)
            for name in expected:
                model = load(folder, name + ".json")
                self.assertEqual(model["scheme"], name)
                self.assertEqual(model["fitting_rows"], 3587)
                self.assertEqual(model["training_end"], "2025-08-31")

    def test_saved_regression_predictions(self):
        saved = load_models()
        for rows in (self.validation, self.test):
            expected, _ = compare(self.train, rows, include_correction=True)
            with patch("回归公共模块.least_squares", side_effect=AssertionError("评估不应重新拟合")):
                actual, _ = compare(self.train, rows, parameters=saved, include_correction=True)
            pd.testing.assert_frame_equal(expected, actual, rtol=0, atol=1e-7)

    def test_missing_forecast_fallback(self):
        inputs = self.test.drop(columns="passengers").assign(rain_high=np.nan)
        params = load_models()
        for key in ("linear_rain", BASELINE):
            method = MODELS[key]
            no_rain = dict(params[key])
            no_rain["coefficients"] = no_rain.pop("fallback")
            actual = method.predict_from_parameters(inputs, params[key])
            expected = method.predict_from_parameters(inputs, no_rain)
            np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-7)

    def test_threshold_ties(self):
        self.assertEqual(best_f2_threshold([1, 0, 0], [.8, .8, .1]), .8)

    def test_published_results(self):
        published = pd.read_csv(EVAL / DAILY_FILE, parse_dates=["date"], float_precision="round_trip")
        pd.testing.assert_frame_equal(self.daily, published, rtol=0, atol=1e-7)
        error = published.predicted_passengers - published.actual_passengers
        self.assertAlmostEqual(error.abs().mean(), 9971.78, places=2)
        self.assertAlmostEqual(np.sqrt((error**2).mean()), 12954.22, places=2)
        self.assertTrue(published.alert.eq(published.probability >= published.alert_threshold).all())
        self.assertEqual((published.actual_high.sum(), published.alert.sum(),
                          (published.actual_high & published.alert).sum()), (353, 451, 340))
