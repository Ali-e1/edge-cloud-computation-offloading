"""Nuclio HTTP handler for health, binary echo, and ONNX image classification."""

import hashlib
import json
import os
import sys
from time import sleep

if "/opt/app" not in sys.path:
    sys.path.insert(0, "/opt/app")

from app.workload import WORKLOAD_VERSION, analyze_image_stats, classify_image

SITE_ID = os.environ.get("SITE_ID", "edge")
INTRA_OP_NUM_THREADS = int(os.environ.get("INTRA_OP_NUM_THREADS", "2"))
FAULT_HOLD_ID = os.environ.get("FAULT_HOLD_REQUEST_ID")


def handler(context, event):
    def reply(status_code, *, headers=None, **fields):
        return context.Response(
            status_code=status_code,
            content_type="application/json",
            headers=headers or {},
            body=json.dumps({"site_id": SITE_ID, **fields}),
        )

    if event.path == "/health":
        if event.method != "GET":
            return reply(405, headers={"Allow": "GET"}, error="Use GET for /health")
        return reply(
            200,
            status="ready",
            workload_version=WORKLOAD_VERSION,
            intra_op_num_threads=INTRA_OP_NUM_THREADS,
        )

    if event.path not in ("/echo", "/classify", "/stats"):
        return reply(404, error="Unknown endpoint")
    if event.method != "POST":
        return reply(405, headers={"Allow": "POST"}, error=f"Use POST for {event.path}")

    request_id = event.get_header("X-Request-ID")
    if not request_id or not request_id.strip():
        return reply(400, error="Supply an X-Request-ID header")

    if SITE_ID == "edge" and event.path == "/classify" and request_id == FAULT_HOLD_ID:
        # Armed only by the fault overlay. The host kills this worker after receipt.
        context.logger.info(f"fault-accepted {request_id}")
        sleep(8)
        return reply(503, request_id=request_id, error="Fault controller missed the hold window")

    if event.path == "/echo":
        return reply(
            200,
            request_id=request_id,
            payload_bytes=len(event.body),
            sha256=hashlib.sha256(event.body).hexdigest(),
        )

    try:
        if event.path == "/stats":
            return reply(200, request_id=request_id, **analyze_image_stats(event.body))
        result = classify_image(
            event.body,
            intra_op_num_threads=INTRA_OP_NUM_THREADS,
            workload_version=WORKLOAD_VERSION,
        )
    except (TypeError, ValueError) as exc:
        return reply(400, request_id=request_id, error=str(exc))

    return reply(
        200,
        request_id=request_id,
        workload_version=WORKLOAD_VERSION,
        **result,
    )
