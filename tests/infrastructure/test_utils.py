"""Tests para utils: hash, time, url."""
import pytest
from datetime import datetime, UTC, timedelta

from utils.hash_utils import compute_trade_hash, compute_string_hash
from utils.time_utils import theta_decay_score, capital_lock_penalty, days_to_resolution
from utils.url_utils import normalize_url, extract_domain, is_trusted, is_blocked, filter_urls


class TestHashUtils:
    def test_same_inputs_produce_same_hash(self):
        ts = datetime(2026, 3, 1, 12, 0, 0)
        h1 = compute_trade_hash("market-1", "YES", 0.65, 100.0, ts)
        h2 = compute_trade_hash("market-1", "YES", 0.65, 100.0, ts)
        assert h1 == h2

    def test_different_inputs_produce_different_hash(self):
        ts = datetime(2026, 3, 1, 12, 0, 0)
        h1 = compute_trade_hash("market-1", "YES", 0.65, 100.0, ts)
        h2 = compute_trade_hash("market-1", "NO", 0.65, 100.0, ts)
        assert h1 != h2

    def test_hash_is_64_chars(self):
        ts = datetime(2026, 3, 1, 12, 0, 0)
        h = compute_trade_hash("m1", "YES", 0.5, 50.0, ts)
        assert len(h) == 64

    def test_string_hash_deterministic(self):
        h1 = compute_string_hash("hello world")
        h2 = compute_string_hash("hello world")
        assert h1 == h2


class TestTimeUtils:
    def test_urgency_max_for_near_resolution(self):
        soon = datetime.now(UTC) + timedelta(days=1)
        score = theta_decay_score(soon)
        assert score == pytest.approx(1.0)

    def test_urgency_zero_for_far_resolution(self):
        far = datetime.now(UTC) + timedelta(days=60)
        score = theta_decay_score(far)
        assert score == pytest.approx(0.0)

    def test_urgency_between_for_mid_range(self):
        mid = datetime.now(UTC) + timedelta(days=15)
        score = theta_decay_score(mid)
        assert 0.0 < score < 1.0

    def test_capital_lock_penalty_applied_for_low_urgency(self):
        far = datetime.now(UTC) + timedelta(days=60)
        penalty = capital_lock_penalty(far)
        assert penalty == pytest.approx(0.60)

    def test_capital_lock_penalty_none_for_high_urgency(self):
        soon = datetime.now(UTC) + timedelta(days=1)
        penalty = capital_lock_penalty(soon)
        assert penalty == pytest.approx(1.0)

    def test_days_to_resolution_positive(self):
        future = datetime.now(UTC) + timedelta(days=10)
        days = days_to_resolution(future)
        assert days == pytest.approx(10.0, abs=0.1)

    def test_days_to_resolution_zero_for_past(self):
        past = datetime.now(UTC) - timedelta(days=5)
        days = days_to_resolution(past)
        assert days == pytest.approx(0.0)


class TestUrlUtils:
    def test_trusted_domain_recognized(self):
        assert is_trusted("https://reuters.com/article/test") is True
        assert is_trusted("https://www.reuters.com/article/test") is True

    def test_blocked_domain_recognized(self):
        assert is_blocked("https://twitter.com/user/status/123") is True
        assert is_blocked("https://x.com/post") is True

    def test_untrusted_not_trusted(self):
        assert is_trusted("https://randomsite.com/article") is False

    def test_normalize_removes_fragment(self):
        url = "https://reuters.com/article#section"
        assert "#" not in normalize_url(url)

    def test_extract_domain_strips_www(self):
        assert extract_domain("https://www.reuters.com/article") == "reuters.com"

    def test_filter_removes_blocked(self):
        urls = ["https://reuters.com/news", "https://twitter.com/post"]
        result = filter_urls(urls)
        assert len(result) == 1
        assert "reuters.com" in result[0]

    def test_filter_trusted_only(self):
        urls = ["https://reuters.com/news", "https://randomsite.com/article"]
        result = filter_urls(urls, trusted_only=True)
        assert len(result) == 1
