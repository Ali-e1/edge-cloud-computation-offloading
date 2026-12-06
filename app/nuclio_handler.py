"""HTTP transport checks for the single Nuclio edge worker."""

import hashlib
import json


def handler(context, event):
    def reply(status_code, *, headers=None, **fields):
        return context.Response(
            status_code=status_code,
            content_type="application/json",
            headers=headers or {},
            body=json.dumps({"site_id": "edge", **fields}),
        )

    if event.path == "/health":
        if event.method != "GET":
            return reply(405, headers={"Allow": "GET"}, error="Use GET for /health")
        return reply(200, status="ready")
    if event.path != "/echo":
        return reply(404, error="Unknown endpoint")
    if event.method != "POST":
        return reply(405, headers={"Allow": "POST"}, error="Use POST for /echo")

    request_id = event.get_header("X-Request-ID")
    if not request_id or not request_id.strip():
        return reply(400, error="Supply an X-Request-ID header")

    return reply(
        200,
        request_id=request_id,
        payload_bytes=len(event.body),
        sha256=hashlib.sha256(event.body).hexdigest(),
    )
