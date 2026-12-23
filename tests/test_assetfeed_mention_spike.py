"""examples/assetfeed_mention_spike.py, against mocked API responses only."""

import importlib.util
import io
import json
import urllib.error
from datetime import date, timedelta
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "examples" / "assetfeed_mention_spike.py"
_SPEC = importlib.util.spec_from_file_location("assetfeed_mention_spike", _PATH)
demo = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(demo)

TODAY = date(2026, 12, 20)
# Counts arrive late: the newest point here is the day before yesterday.
LATEST = TODAY - timedelta(days=2)


def _payload(latest, before=(100,) * 6, end=LATEST):
    """A get_chart_data body: the earlier days, then the one being judged."""
    values = [*before, latest]
    series = [
        {"date": (end - timedelta(days=len(values) - 1 - i)).isoformat(), "value": v}
        for i, v in enumerate(values)
    ]
    return {"success": True, "data": {"kind": "mentions", "series": series}, "meta": None}


def test_judges_the_latest_day_that_arrived():
    assert demo.mention_ratio(_payload(300), TODAY) == (LATEST, 3.0)


def test_six_points_are_enough():
    # A seven-day window whose newest day has not been published yet.
    assert demo.mention_ratio(_payload(300, before=(100,) * 5), TODAY) == (LATEST, 3.0)


def test_only_the_five_days_before_the_judged_one_count():
    payload = _payload(300, before=(9000, 100, 100, 100, 100, 100))
    assert demo.mention_ratio(payload, TODAY) == (LATEST, 3.0)


def test_a_null_newest_day_is_skipped_not_read_as_zero():
    payload = _payload(None, before=(100, 100, 100, 100, 100, 300))
    assert demo.mention_ratio(payload, TODAY) == (LATEST - timedelta(days=1), 3.0)


@pytest.mark.parametrize("age", [1, 3])
def test_does_not_depend_on_how_late_the_counts_are(age):
    end = TODAY - timedelta(days=age)
    assert demo.mention_ratio(_payload(120, end=end), TODAY) == (end, 1.2)


def test_a_point_for_the_unfinished_day_is_ignored():
    payload = _payload(120, end=TODAY - timedelta(days=1))
    payload["data"]["series"].append({"date": TODAY.isoformat(), "value": 99999})
    assert demo.mention_ratio(payload, TODAY) == (TODAY - timedelta(days=1), 1.2)


def test_the_judged_day_is_not_part_of_its_own_baseline():
    payload = _payload(800, before=(100, 150, 50, 100, 80, 120))
    assert demo.mention_ratio(payload, TODAY) == (LATEST, 8.0)


@pytest.mark.parametrize(
    "payload",
    [
        {"success": False},
        {"success": True, "data": {"series": []}},
        _payload(300, before=(100,) * 4),
        _payload(300, before=(100, 100, None, 100, 100, 100)),
        _payload(5, before=(0,) * 5),
        _payload(300, end=TODAY - timedelta(days=8)),
    ],
    ids=["failed", "empty", "five-points", "gap", "zero-baseline", "stale"],
)
def test_missing_data_is_an_error_not_a_quiet_day(payload):
    with pytest.raises(demo.CheckFailed):
        demo.mention_ratio(payload, TODAY)


def test_rule_pauses_on_a_spike_and_stays_silent_below_it():
    assert [i["intent"] for i in demo.evaluate(3.0, LATEST)] == ["PAUSE"]
    assert demo.evaluate(2.99, LATEST) == ()


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _serve(monkeypatch, body):
    seen = []

    def fake_open(request, timeout):
        seen.append(request)
        if isinstance(body, Exception):
            raise body
        return _Response(body if isinstance(body, bytes) else json.dumps(body).encode())

    monkeypatch.setattr(demo, "_open", fake_open)
    monkeypatch.setenv("ASSETFEED_API_KEY", "test-key")
    return seen


def test_spike_exits_3_and_sends_the_documented_request(monkeypatch, capsys):
    seen = _serve(monkeypatch, _payload(450))

    assert demo.main(["bitcoin"], today=TODAY) == 3

    request = seen[0]
    assert request.full_url == (
        "https://api.assetfeed.com/api/v2/get_chart_data"
        "?class=crypto&identifier=bitcoin&kind=mentions&days=7"
    )
    assert request.get_header("Authorization") == "Bearer test-key"
    out = capsys.readouterr().out
    assert "4.50 for 2026-12-18" in out and "PAUSE" in out
    assert "test-key" not in out


def test_quiet_day_exits_0(monkeypatch, capsys):
    seen = _serve(monkeypatch, _payload(100))

    assert demo.main(["AAPL", "--class", "stock"], today=TODAY) == 0
    assert "class=stock&identifier=AAPL" in seen[0].full_url
    assert "PAUSE" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "body",
    [
        urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None),
        urllib.error.URLError("offline"),
        b"<html>",
    ],
    ids=["http", "network", "not-json"],
)
def test_failed_request_exits_2(monkeypatch, capsys, body):
    _serve(monkeypatch, body)

    assert demo.main(["bitcoin"], today=TODAY) == 2
    assert "could not check" in capsys.readouterr().err


def test_no_key_exits_2_without_a_request(monkeypatch, capsys):
    seen = _serve(monkeypatch, _payload(100))
    monkeypatch.delenv("ASSETFEED_API_KEY")

    assert demo.main(["bitcoin"], today=TODAY) == 2
    assert seen == []
    assert "ASSETFEED_API_KEY" in capsys.readouterr().err


def test_the_key_does_not_follow_a_redirect():
    assert demo._NoRedirect().redirect_request(None, None, 302, "", {}, "https://elsewhere") is None
