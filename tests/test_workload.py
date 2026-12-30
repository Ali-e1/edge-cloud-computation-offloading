import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageOps

from app import workload
from app.workload import (
    WORKLOAD_VERSION,
    analyze_image_stats,
    classify_image,
    expected_confidence,
)

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "data" / "small" / "cat.jpg"
DATA = ROOT / "data"
KNOWN = json.loads((DATA / "known_answers.json").read_text())


def test_frozen_corpus_and_model():
    checksums = json.loads((DATA / "sha256.json").read_text())
    images = {path.relative_to(DATA).as_posix() for path in DATA.glob("*/*.jpg")}
    assert KNOWN["workload_version"] == WORKLOAD_VERSION
    assert len(images) == 60
    assert images == set(KNOWN["answers"])
    assert {name[6:] for name in images if name.startswith("small/")} == {
        name[6:] for name in images if name.startswith("large/")
    }
    assert set(checksums) == images | {KNOWN["model"]}
    for path, digest in checksums.items():
        assert hashlib.sha256((DATA / path).read_bytes()).hexdigest() == digest, path


@pytest.mark.parametrize("relative", sorted(KNOWN["answers"]))
def test_known_answer_and_json_output(relative):
    image_path = DATA / relative
    sample = KNOWN["answers"][relative]
    result = classify_image(image_path.read_bytes())
    assert result["label"] == sample["label"]
    assert result["confidence"] == pytest.approx(expected_confidence(sample), abs=1e-7)
    assert result["payload_bytes"] == image_path.stat().st_size
    assert result["latency_ms"] >= 0
    assert set(result) == {"label", "confidence", "latency_ms", "payload_bytes"}
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("threads", [1, 2])
def test_cpu_session_enables_quantization_precision(threads):
    # On a VNNI CPU the image tests would still pass if this setting were removed.
    session = workload._session(str(workload.MODEL_PATH), threads)
    options = session.get_session_options()
    assert options.get_session_config_entry("session.x64quantprecision") == "1"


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


@pytest.mark.parametrize("relative", ["small/cat.jpg", "large/airplane.jpg"])
def test_histograms_match_full_resolution_statistics(relative):
    path = DATA / relative
    result = analyze_image_stats(path.read_bytes())
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        gray = np.asarray(image.convert("L"))
        rgb = np.asarray(image)
    assert result["rgb_means"] == pytest.approx(rgb.mean(axis=(0, 1)), abs=1e-8)
    assert result["rgb_stds"] == pytest.approx(rgb.std(axis=(0, 1)), abs=1e-8)
    assert result["grayscale_brightness"] == pytest.approx(gray.mean(), abs=1e-8)
    assert result["grayscale_contrast"] == pytest.approx(gray.std(), abs=1e-8)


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
