import json
from pathlib import Path

import pytest

from app.workload import WORKLOAD_VERSION, analyze_image_stats, classify_image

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


def test_stats_returns_image_dimensions_and_channel_statistics():
    result = analyze_image_stats(IMAGE.read_bytes())
    assert result["width"] > 0
    assert result["height"] > 0
    assert result["aspect_ratio"] == pytest.approx(result["width"] / result["height"])
    assert len(result["rgb_means"]) == len(result["rgb_stds"]) == 3
    assert all(0 <= value <= 255 for value in result["rgb_means"])
    assert all(value >= 0 for value in result["rgb_stds"])
    assert 0 <= result["grayscale_brightness"] <= 255
    assert result["grayscale_contrast"] >= 0
    assert result["payload_bytes"] == IMAGE.stat().st_size
    assert result["latency_ms"] >= 0
    assert result["workload_version"] == "image-stats-v1"


def test_stats_rejects_malformed_image_bytes():
    for bad in (b"", b"not an image"):
        with pytest.raises(ValueError):
            analyze_image_stats(bad)


def test_stats_small_and_large_payloads_report_matching_sizes():
    small = (ROOT / "data" / "small" / "cat.jpg").read_bytes()
    large = (ROOT / "data" / "large" / "cat.jpg").read_bytes()
    small_result = analyze_image_stats(small)
    large_result = analyze_image_stats(large)
    assert len(large) > len(small)
    assert large_result["payload_bytes"] == len(large)
    assert small_result["payload_bytes"] == len(small)
