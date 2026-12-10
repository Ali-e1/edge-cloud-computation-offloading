"""Protocol and trace regression checks. deploy.tier_check exercises the live stack."""

import json
from types import SimpleNamespace

import pytest

from app.nuclio_handler import handler
from deploy import pilot_check as pilot
from deploy.run_pilot import validate_trace


def invoke(path, body, request_id="sample"):
    context = SimpleNamespace(Response=lambda **kwargs: SimpleNamespace(**kwargs))
    event = SimpleNamespace(path=path, method="POST", body=body,
                            get_header=lambda name: request_id)
    response = handler(context, event)
    return response.status_code, json.loads(response.body)


def test_stats_api():
    payload = (pilot.DATA / "small/cat.jpg").read_bytes()
    code, result = invoke("/stats", payload)
    assert code == 200 and result["request_id"] == "sample"
    assert result["workload_version"] == "image-stats-v1"
    assert result["payload_bytes"] == len(payload)
    pilot.compare_stats(pilot.analyze_image_stats(payload), result)
    assert invoke("/stats", b"invalid")[0] == 400
    assert invoke("/stats", payload, "")[0] == 400


@pytest.mark.parametrize("bad_field", ["site_id", "request_id"])
def test_remote_rejects_wrong_identity(monkeypatch, bad_field):
    reply = {"site_id": "edge", "request_id": "test"}
    reply[bad_field] = "wrong"
    monkeypatch.setattr(pilot, "read_json", lambda request: reply)
    with pytest.raises(ValueError, match="Incorrect site"):
        pilot.remote("edge", "classify", b"payload", "test")


def test_bad_reference_cannot_silently_skip_checks(monkeypatch, tmp_path):
    monkeypatch.setattr(pilot, "DATA", tmp_path)
    with pytest.raises(FileNotFoundError):
        pilot.corpus()
    (tmp_path / "known_answers.json").write_text(json.dumps({
        "workload_version": pilot.WORKLOAD_VERSION, "answers": {}}))
    (tmp_path / "sha256.json").write_text("{}")
    with pytest.raises(ValueError, match="incomplete"):
        pilot.corpus()


def test_remote_confidence_mismatch(monkeypatch):
    known = pilot.corpus()["small/cat.jpg"]
    payload = (pilot.DATA / "small/cat.jpg").read_bytes()
    reply = {**known, "confidence": 0.1, "workload_version": pilot.WORKLOAD_VERSION, "latency_ms": 1}
    monkeypatch.setattr(pilot, "remote", lambda *args: reply)
    with pytest.raises(ValueError, match="Prediction mismatch"):
        pilot.measure("edge", "classify", payload, "test", known)


def test_paired_trace_invariants():
    rows = []
    for profile in ("original", "calibrated"):
        for image, sample in pilot.corpus().items():
            for task in ("classify", "stats"):
                for trial, first in enumerate(("device", "edge")):
                    rows.append(dict(profile=profile, image=image, task=task, trial=trial,
                                     payload_bytes=sample["payload_bytes"], first=first,
                                     request_id=str(len(rows)), validated=True, device_ms=1,
                                     edge_ms=2, echo_rtt_ms=1, device_worker_ms=1, edge_worker_ms=1))
    validate_trace(rows, 2)
    for change in ({"first": "edge"}, {"validated": False}, {"request_id": "1"},
                   {"edge_ms": float("nan")}, {"trial": 1}, {"payload_bytes": 1}):
        with pytest.raises(ValueError):
            validate_trace([{**rows[0], **change}, *rows[1:]], 2)
    with pytest.raises(ValueError):
        validate_trace(rows[:-1], 2)
