"""Tests para los modelos de memoria Live-Evo."""
import pytest
from config.constants import ALPHA, BETA, PURGE_WEIGHT_THRESHOLD, PURGE_MIN_APPLICATIONS
from core.models.memory import Experience, Guideline


class TestExperienceWeights:
    def test_reinforce_increases_weight(self):
        exp = Experience(
            trade_id="t1", market_id="m1", regime="BULL",
            semantic_summary="test", reasoning_snippet="test",
            outcome=1, brier_score=0.1, confidence_weight=0.5,
        )
        initial = exp.confidence_weight
        exp.reinforce()
        assert exp.confidence_weight > initial

    def test_decay_decreases_weight(self):
        exp = Experience(
            trade_id="t1", market_id="m1", regime="BULL",
            semantic_summary="test", reasoning_snippet="test",
            outcome=0, brier_score=0.9, confidence_weight=0.5,
        )
        initial = exp.confidence_weight
        exp.decay()
        assert exp.confidence_weight < initial

    def test_reinforce_never_exceeds_one(self):
        exp = Experience(
            trade_id="t1", market_id="m1", regime="BULL",
            semantic_summary="test", reasoning_snippet="test",
            outcome=1, brier_score=0.0, confidence_weight=0.99,
        )
        for _ in range(100):
            exp.reinforce()
        assert exp.confidence_weight <= 1.0

    def test_decay_never_below_zero(self):
        exp = Experience(
            trade_id="t1", market_id="m1", regime="BULL",
            semantic_summary="test", reasoning_snippet="test",
            outcome=0, brier_score=1.0, confidence_weight=0.01,
        )
        for _ in range(100):
            exp.decay()
        assert exp.confidence_weight >= 0.0


class TestGuidelineWeights:
    def test_reinforce_increases_weight_and_counters(self):
        g = Guideline(guideline_id="g1", text="test heuristic")
        initial_weight = g.weight
        g.reinforce()
        assert g.weight > initial_weight
        assert g.n_applications == 1
        assert g.n_correct == 1

    def test_decay_decreases_weight(self):
        g = Guideline(guideline_id="g1", text="test heuristic")
        initial_weight = g.weight
        g.decay()
        assert g.weight < initial_weight
        assert g.n_applications == 1
        assert g.n_correct == 0

    def test_should_purge_when_weight_low_and_enough_applications(self):
        g = Guideline(
            guideline_id="g1", text="bad heuristic",
            weight=0.05,
            n_applications=PURGE_MIN_APPLICATIONS,
        )
        assert g.should_purge is True

    def test_should_not_purge_when_few_applications(self):
        g = Guideline(
            guideline_id="g1", text="new heuristic",
            weight=0.05,
            n_applications=2,
        )
        assert g.should_purge is False

    def test_accuracy_calculation(self):
        g = Guideline(guideline_id="g1", text="test", n_applications=10, n_correct=7)
        assert g.accuracy == pytest.approx(0.70)

    def test_accuracy_none_when_no_applications(self):
        g = Guideline(guideline_id="g1", text="test")
        assert g.accuracy is None
