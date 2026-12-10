"""Deterministic CPU image classification with quantized MobileNetV2.

The model is stored at ``data/mobilenetv2-12-int8.onnx``. Input is encoded
image data (JPEG/PNG bytes); output contains only JSON-compatible scalars.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from time import perf_counter
from typing import Any
import io
import platform

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps, ImageStat, UnidentifiedImageError

WORKLOAD_VERSION = "mobilenetv2-int8-v1"
MODEL_PATH = Path(__file__).resolve().parents[1] / "data" / "mobilenetv2-12-int8.onnx"
INPUT_SIZE = (224, 224)
_MEAN = np.asarray([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 3, 1, 1)
_STD = np.asarray([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 3, 1, 1)


def expected_confidence(sample: dict) -> float:
    """Use a measured CPU-specific reference only where the two builds diverge."""
    if platform.machine().lower() in {"arm64", "aarch64"}:
        return sample.get("confidence_arm64", sample["confidence"])
    return sample["confidence"]


@lru_cache(maxsize=8)
def _session(model_path: str, intra_op_num_threads: int) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.intra_op_num_threads = intra_op_num_threads
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    return ort.InferenceSession(
        model_path, sess_options=options, providers=["CPUExecutionProvider"]
    )


def classify_image(
    image_bytes: bytes,
    *,
    model_path: str | Path | None = None,
    intra_op_num_threads: int = 1,
    workload_version: str = WORKLOAD_VERSION,
) -> dict[str, Any]:
    """Classify encoded image bytes using the CPU ONNX model.

    Args:
        image_bytes: Non-empty JPEG/PNG (or another Pillow-readable) byte string.
        model_path: Path to the quantized MobileNetV2 ONNX model.
        intra_op_num_threads: Positive ONNX Runtime CPU thread count.
        workload_version: Non-empty identifier echoed by deployments.

    Returns:
        A JSON-compatible dict with ``label``, ``confidence``, ``latency_ms``
        and ``payload_bytes``. Label is the stable ImageNet class index, e.g.
        ``imagenet:281``; confidence is its softmax probability.

    Raises:
        TypeError/ValueError for invalid arguments or malformed image bytes;
        FileNotFoundError if the model file is absent.
    """
    if not isinstance(image_bytes, bytes):
        raise TypeError("image_bytes must be bytes")
    if not image_bytes:
        raise ValueError("image_bytes must not be empty")
    if isinstance(intra_op_num_threads, bool) or not isinstance(intra_op_num_threads, int):
        raise TypeError("intra_op_num_threads must be an integer")
    if intra_op_num_threads < 1:
        raise ValueError("intra_op_num_threads must be >= 1")
    if not isinstance(workload_version, str) or not workload_version.strip():
        raise ValueError("workload_version must be a non-empty string")
    path = Path(model_path if model_path is not None else MODEL_PATH).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"ONNX model not found: {path}")

    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image = ImageOps.fit(image, INPUT_SIZE, method=Image.Resampling.BILINEAR)
            pixels = np.asarray(image, dtype=np.float32) / np.float32(255.0)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("image_bytes must contain a valid encoded image") from exc

    tensor = (pixels.transpose(2, 0, 1)[None, ...] - _MEAN) / _STD
    session = _session(str(path), intra_op_num_threads)
    input_name = session.get_inputs()[0].name
    started = perf_counter()
    logits = np.asarray(session.run(None, {input_name: tensor})[0], dtype=np.float64).reshape(-1)
    latency_ms = (perf_counter() - started) * 1000.0

    # Stable softmax in float64; argmax selects the first class on ties.
    shifted = logits - np.max(logits)
    probabilities = np.exp(shifted)
    probabilities /= probabilities.sum()
    top_index = int(np.argmax(probabilities))
    return {
        "label": f"imagenet:{top_index}",
        "confidence": float(probabilities[top_index]),
        "latency_ms": float(latency_ms),
        "payload_bytes": len(image_bytes),
    }


def analyze_image_stats(
    image_bytes: bytes,
    *,
    workload_version: str = "image-stats-v1",
) -> dict[str, Any]:
    """Return deterministic pixel and payload statistics without inference."""
    if not isinstance(image_bytes, bytes):
        raise TypeError("image_bytes must be bytes")
    if not image_bytes:
        raise ValueError("image_bytes must not be empty")
    if not isinstance(workload_version, str) or not workload_version.strip():
        raise ValueError("workload_version must be a non-empty string")

    started = perf_counter()
    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            rgb_image = ImageOps.exif_transpose(source).convert("RGB")
            # Histograms avoid several full-resolution float64 arrays on the device.
            rgb = ImageStat.Stat(rgb_image)
            grayscale = ImageStat.Stat(rgb_image.convert("L"))
            width, height = rgb_image.size
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("image_bytes must contain a valid encoded image") from exc

    return {
        "width": int(width),
        "height": int(height),
        "aspect_ratio": float(width / height),
        "rgb_means": rgb.mean,
        "rgb_stds": rgb.stddev,
        "grayscale_brightness": grayscale.mean[0],
        "grayscale_contrast": grayscale.stddev[0],
        "payload_bytes": len(image_bytes),
        "latency_ms": float((perf_counter() - started) * 1000.0),
        "workload_version": workload_version,
    }
