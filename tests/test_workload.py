import json
from pathlib import Path

import pytest

from app.workload import WORKLOAD_VERSION, classify_image

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "data" / "small" / "cat.jpg"


@pytest.mark.parametrize("relative", ["small/cat.jpg", "large/cat.jpg"])
def test_known_answer_and_json_output(relative):
    known = json.loads((ROOT / "data" / "known_answers.json").read_text())
    image_path = ROOT / "data" / relative
    sample = known["answers"][relative]
    result = classify_image(image_path.read_bytes())
    assert result["label"] == sample["label"]
    assert result["confidence"] == pytest.approx(sample["confidence"], abs=1e-7)
    assert result["payload_bytes"] == image_path.stat().st_size
    assert result["latency_ms"] >= 0
    assert set(result) == {"label", "confidence", "latency_ms", "payload_bytes"}
    json.dumps(result, allow_nan=False)


def test_prediction_is_deterministic():
    data = IMAGE.read_bytes()
    a = classify_image(data)
    b = classify_image(data)
    assert a["label"] == b["label"]
    assert a["confidence"] == b["confidence"]
    assert a["payload_bytes"] == b["payload_bytes"]


@pytest.mark.parametrize("bad", [b"", b"not an image", bytearray(b"abc")])
def test_rejects_malformed_input(bad):
    with pytest.raises((TypeError, ValueError)):
        classify_image(bad)


@pytest.mark.parametrize("kwargs", [
    {"intra_op_num_threads": 0},
    {"intra_op_num_threads": True},
    {"workload_version": "  "},
])
def test_rejects_invalid_configuration(kwargs):
    with pytest.raises((TypeError, ValueError)):
        classify_image(IMAGE.read_bytes(), **kwargs)


def test_default_workload_version_is_documented():
    assert WORKLOAD_VERSION == "mobilenetv2-int8-v1"
