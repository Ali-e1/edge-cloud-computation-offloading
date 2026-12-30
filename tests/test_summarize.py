"""Tests for Part 04 accounting invariants and trace summarization."""

from __future__ import annotations

import pytest

from experiments.summarize import summarize_records


def test_accounting_invariant_and_deduplication():
    records = [
        {"policy": "adaptive", "request_id": "r1", "final_site": "edge", "attempts": 1, "total_ms": 120.0, "on_time": True, "result": {"label": "imagenet:1"}},
        {"policy": "adaptive", "request_id": "r1", "final_site": "edge", "attempts": 1, "total_ms": 120.0, "on_time": True, "result": {"label": "imagenet:1"}},
        {"policy": "adaptive", "request_id": "r2", "final_site": "device", "attempts": 2, "total_ms": 1250.0, "on_time": False, "result": {"label": "imagenet:2"}},
        {"policy": "adaptive", "request_id": "r3", "final_site": "device", "attempts": 2, "total_ms": 999.0, "on_time": False, "result": {"label": "bad"}},
    ]
    rows = summarize_records(records, scenario="normal")
    assert len(rows) == 1
    row = rows[0]
    assert row["total_issued"] == 3
    assert row["duplicates_ignored"] == 1
    assert row["on_time"] + row["late_correct"] + row["failed"] == row["total_issued"]
    assert row["on_time"] == 1
    assert row["late_correct"] == 1
    assert row["failed"] == 1


def test_accounting_invariant_raises_on_corrupt_count():
    # Missing request_id triggers KeyError as a sanity check on malformed input.
    with pytest.raises(KeyError):
        summarize_records([{"policy": "device", "on_time": True, "result": {"label": "imagenet:1"}}], scenario="bad")
