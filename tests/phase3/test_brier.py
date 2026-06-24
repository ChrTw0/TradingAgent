"""Tests para el cálculo de Brier Score."""
import pytest
from core.models.metrics import BrierScore, CalibrationBucket


class TestBrierScore:
    def test_perfect_prediction_yes(self):
        bs = BrierScore.compute("t1", estimated_probability=1.0, binary_outcome=1)
        assert bs.score == pytest.approx(0.0)

    def test_perfect_prediction_no(self):
        bs = BrierScore.compute("t1", estimated_probability=0.0, binary_outcome=0)
        assert bs.score == pytest.approx(0.0)

    def test_worst_prediction(self):
        bs = BrierScore.compute("t1", estimated_probability=1.0, binary_outcome=0)
        assert bs.score == pytest.approx(1.0)

    def test_neutral_prediction(self):
        bs = BrierScore.compute("t1", estimated_probability=0.5, binary_outcome=1)
        assert bs.score == pytest.approx(0.25)

    def test_score_formula(self):
        # BS = (p - o)^2
        bs = BrierScore.compute("t1", estimated_probability=0.7, binary_outcome=0)
        assert bs.score == pytest.approx(0.49)


class TestCalibrationBucket:
    def test_win_rate_calculation(self):
        bucket = CalibrationBucket(lower=0.60, upper=0.70, n_trades=10, n_correct=7)
        assert bucket.win_rate == pytest.approx(0.70)

    def test_win_rate_none_when_empty(self):
        bucket = CalibrationBucket(lower=0.60, upper=0.70)
        assert bucket.win_rate is None

    def test_calibration_error_positive_means_overconfident(self):
        # Declara 65% de confianza (mid bucket) pero solo acierta 50%
        bucket = CalibrationBucket(lower=0.60, upper=0.70, n_trades=10, n_correct=5)
        # error = mid(0.65) - win_rate(0.50) = 0.15 → positivo = sobreconfianza
        assert bucket.calibration_error == pytest.approx(0.15)

    def test_calibration_error_none_when_empty(self):
        bucket = CalibrationBucket(lower=0.60, upper=0.70)
        assert bucket.calibration_error is None
