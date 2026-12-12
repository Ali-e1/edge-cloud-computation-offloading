"""One gateway per site, sharing the Nuclio container's CPU budget."""

import json
import os
import signal
import subprocess
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, sleep

CGROUP = Path("/sys/fs/cgroup")


def cpu_seconds():
    usage = dict(row.split() for row in (CGROUP / "cpu.stat").read_text().splitlines())
    return int(usage["usage_usec"]) / 1_000_000


class Load:
    def __init__(self):
        quota, period = (CGROUP / "cpu.max").read_text().split()
        self.cores = int(quota) / int(period)
        self.lock = Lock()
        self.active = 0
        self.last = monotonic(), cpu_seconds()
        self.percent = 0.0

    def sample_cpu(self):
        while True:
            sleep(0.25)
            now = monotonic()
            elapsed = now - self.last[0]
            used = cpu_seconds()
            with self.lock:
                self.percent = round(100 * (used - self.last[1]) / (elapsed * self.cores), 2)
                self.last = now, used

    def snapshot(self):
        with self.lock:
            return {"active_requests": self.active, "cpu_pct": self.percent}


class Gateway(BaseHTTPRequestHandler):
    def send_body(self, status, body, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/health":
            self.forward()
            return
        # The processor readiness listener stays responsive even at full worker load.
        conn = HTTPConnection("127.0.0.1", 8082, timeout=1)
        try:
            conn.request("GET", "/ready")
            ready = conn.getresponse().status == 200
        except (OSError, HTTPException):
            ready = False
        finally:
            conn.close()
        fields = {**self.server.info, **self.server.load.snapshot(),
                  "status": "ready" if ready else "unavailable"}
        self.send_body(200 if ready else 503, json.dumps(fields).encode())

    def forward(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_error(400)
        if not 0 <= size <= 8388608:
            return self.send_error(413)
        body = self.rfile.read(size)
        if len(body) != size:
            return self.send_error(400)
        headers = {k: self.headers[k] for k in ("X-Request-ID", "Content-Type") if k in self.headers}
        conn = HTTPConnection("127.0.0.1", 8080, timeout=15)
        load = self.server.load
        with load.lock:
            load.active += 1
        try:
            conn.request(self.command, self.path, body, headers)
            reply = conn.getresponse()
            data = reply.read()
            allowed = [("Allow", reply.getheader("Allow"))] if reply.getheader("Allow") else []
        except (OSError, HTTPException):
            return self.send_body(502, b'{"error":"Nuclio unavailable"}')
        finally:
            with load.lock:
                load.active -= 1
            conn.close()
        self.send_body(reply.status, data, allowed)

    do_POST = forward

    def log_message(self, fmt, *args):
        pass


def main():
    config = Path("/etc/nuclio/config/processor/processor.yaml")
    workers = int(os.environ["CAPACITY"])
    # Set the processor worker count and advertised capacity from the same value.
    text = config.read_text()
    if text.count("numWorkers: 1") != 1 or workers < 1:
        raise ValueError("Invalid Nuclio worker configuration")
    runtime = Path("/tmp/processor.yaml")
    runtime.write_text(text.replace("numWorkers: 1", f"numWorkers: {workers}")
                       .replace("pilot-edge", os.environ["SITE_ID"]))
    with ThreadingHTTPServer(("0.0.0.0", 8090), Gateway) as server:
        server.load = Load()
        with subprocess.Popen(["processor", "--config", str(runtime)]) as processor:
            signal.signal(signal.SIGTERM, lambda *_: processor.terminate())
            try:
                # Read version, site and thread count from the actual Nuclio worker.
                for _ in range(150):
                    if processor.poll() is not None:
                        raise RuntimeError("Nuclio exited during startup")
                    conn = HTTPConnection("127.0.0.1", 8080, timeout=1)
                    try:
                        conn.request("GET", "/health")
                        response = conn.getresponse()
                        if response.status == 200:
                            server.info = {**json.loads(response.read()), "capacity": workers}
                            break
                    except (OSError, HTTPException):
                        pass
                    finally:
                        conn.close()
                    sleep(0.1)
                else:
                    raise RuntimeError("Nuclio did not become ready")
                Thread(target=server.load.sample_cpu, daemon=True).start()
                Thread(target=server.serve_forever, daemon=True).start()
                raise SystemExit(processor.wait())
            finally:
                if processor.poll() is None:
                    processor.terminate()


if __name__ == "__main__":
    main()
