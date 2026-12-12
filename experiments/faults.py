"""Run infrastructure checks in a disposable Compose project (Python 3.11+)."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def run(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, text=True, **kwargs)


def kill_after_receipt(compose, env, request_id):
    edge = run([*compose, "ps", "-q", "edge"], env=env, capture_output=True).stdout.strip()
    if not edge:
        raise RuntimeError("Missing edge container")
    marker = f"fault-accepted {request_id}"
    accepted = Event()
    with subprocess.Popen(["docker", "logs", "--follow", edge], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace") as logs:
        def watch():
            for line in logs.stdout:
                if marker in line:
                    accepted.set()
                    return

        reader = Thread(target=watch, daemon=True)
        reader.start()
        try:
            command = [*compose, "exec", "-T", "device", "python", "-m", "deploy.fault_probe",
                       "crash", request_id]
            with subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True) as client:
                try:
                    if not accepted.wait(20):
                        raise RuntimeError(f"Edge did not log {marker}")
                    run(["docker", "kill", "--signal", "KILL", edge], capture_output=True)
                    stdout, _ = client.communicate(timeout=15)
                    if client.returncode:
                        raise subprocess.CalledProcessError(client.returncode, command)
                finally:
                    if client.poll() is None:
                        client.kill()
        finally:
            if logs.poll() is None:
                logs.terminate()
            reader.join(timeout=3)
    state = json.loads(run(["docker", "inspect", "--format", "{{json .State}}", edge],
                           capture_output=True).stdout)
    if state["Running"] or state["OOMKilled"] or state["ExitCode"] != 137:
        raise RuntimeError(f"Unexpected edge exit after SIGKILL: {state}")
    return {"observed_worker_log": marker, "edge_exit_code": state["ExitCode"], **json.loads(stdout)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Save the verified JSON report to this file")
    args = parser.parse_args()
    request_id = str(uuid4())
    device = json.loads((ROOT / "config/topology.json").read_text())["device"]
    env = dict(os.environ, FAULT_HOLD_REQUEST_ID=request_id,
               DEVICE_PERIOD=str(device["period_us"]), DEVICE_QUOTA=str(device["quota_us"]))
    compose = ["docker", "compose", "-p", "edge-offload-fault-" + request_id[:8],
               "-f", "docker-compose.yml", "-f", "deploy/tiers.yaml", "-f", "deploy/faults.yaml"]
    try:
        run([*compose, "up", "--build", "-d", "--wait", "device", "edge", "cloud", "link"], env=env)
        check = [*compose, "exec", "-T", "device", "python", "-m"]
        tiers = json.loads(run([*check, "deploy.tier_check"], env=env, stdout=subprocess.PIPE).stdout)
        crash = kill_after_receipt(compose, env, request_id)
        run([*compose, "up", "-d", "--wait", "edge"], env=env)
        offline = json.loads(run([*check, "deploy.fault_probe", "offline"],
                                 env=env, stdout=subprocess.PIPE).stdout)
    finally:
        run([*compose, "down", "--rmi", "local"], env=env)
    report = json.dumps({"client": "scripted infrastructure probe", "tiers": tiers,
                         "edge_crash": crash, "link_cut": offline}, indent=2)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
