#!/usr/bin/env python3
"""Root-only detached Windows supervisor for one SMP load or launch stage."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "build/w0-smp-detached"
LOCK = BASE / "active"
XSDB = Path("D:/vivado/2025.2/Vivado/bin/xsdb.bat")
XSDB_SOURCE = Path("D:/vivado/2025.2/Vivado/scripts/xsdb/xsdb/xsdb.tcl")
TCL = ROOT / "scripts/verification/w0_smp_staged_launch.tcl"
UART = ROOT / "scripts/verification/capture_w0_smp_uart.ps1"
CUSTODY = "--confirm-cold-fsbl-only-no-sd-no-competing-masters"
IDLE_SECONDS = 40
XSDB_SECONDS = {"load": 300, "launch": 150}
UART_SECONDS = 240
PAYLOADS = {
    "zImage": ("0a100000", 5070032, "8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59"),
    "direct-smp-diag.dtb": ("0b000000", 14557, "1867774484b19fe1b21a9a1a99130108c92b756beb196ee56fe4bab6117e3e74"),
    "initrd.cpio.gz": ("0b010000", 1321, "bb2b5d42ae6fab7e04bbaeb9428b3a79b28d164ea52e98e15784ce991177f344"),
}
XSDB_SOURCE_SHA256 = "0b5f6b92455330b3ef2491984f327f49d2e49dea79bd5387c8ed14249247ff09"
TCL_SHA256 = "c58847e821cbaede1ce1f399fa185c97af9835b380ad8a3efbaf10d092eceb9d"
UART_SHA256 = "0608299c6cb87d6bf5ef8f37478a075f27977e7dca323c620e8653e705599916"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_local_tools():
    if not XSDB.is_file() or sha(XSDB_SOURCE) != XSDB_SOURCE_SHA256:
        raise ValueError("installed XSDB launcher or reviewed Vivado 2025.2 source is unavailable")
    for path, digest in ((TCL, TCL_SHA256), (UART, UART_SHA256)):
        if hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != digest:
            raise ValueError(f"reviewed script hash mismatch: {path.name}")


def record(run, name, data):
    dest = run / name
    temp = dest.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temp.replace(dest)


def text(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def verify_stage(run, stage, exit_code):
    log = text(run / "xsdb.log")
    marker = {"load": "OBSERVED_THREE_PA_PAYLOADS_ONLY cpu0_still_halted",
              "launch": "OBSERVED_CPU0_RESUME_REQUESTED"}[stage]
    if exit_code != 0 or log.splitlines().count(marker) != 1 or "BLOCKED:" in log:
        raise ValueError(f"{stage} lacks zero exit and its unique terminal marker")
    verify_readbacks(run, PAYLOADS)


def verify_readbacks(run, payloads):
    log = text(run / "xsdb.log")
    expected_lines = [f"PA_READBACK address={address} bytes={count} sha256={digest}"
                      for address, count, digest in payloads.values()]
    if [line for line in log.splitlines() if line.startswith("PA_READBACK ")] != expected_lines:
        raise ValueError(f"{stage} readback receipts do not match all three pinned payloads")
    for name, (_, count, digest) in payloads.items():
        file = run / "readback" / name
        if file.stat().st_size != count or sha(file) != digest:
            raise ValueError(f"saved PA readback does not match: {name}")


def deadline_wait(child, log, *, total, idle=None, peer=None, ready=None):
    start = progress = time.monotonic()
    size = 0
    while True:
        now = time.monotonic()
        length = log.stat().st_size
        if length != size:
            size, progress = length, now
        if now - start >= total or (idle is not None and now - progress >= idle):
            raise TimeoutError("absolute or no-progress deadline")
        status = child.poll()
        if status is not None:
            return status
        if peer is not None and peer.poll() is not None:
            raise RuntimeError("receive-only UART exited while XSDB was active")
        if ready is not None and ready():
            return None
        time.sleep(0.2)


def open_child(command, output, **kwargs):
    with output.open("xb", buffering=0) as stream:
        return subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=stream,
                                stderr=subprocess.STDOUT, **kwargs)


def verify_previous(run):
    receipt = json.loads((run / "result.json").read_text(encoding="utf-8"))
    if receipt.get("stage") != "load" or receipt.get("status") != "PASS":
        raise ValueError("launch requires the completed detached load receipt")
    verify_stage(run, "load", receipt.get("xsdb_exit"))


def xsdb_command(stage):
    # cmd strips the outer /s /c quotes, retaining the two literal path quotes.
    # Reject cmd metacharacters in these fixed paths rather than escaping them.
    if any(c in str(XSDB) + str(TCL) for c in '"%&|<>^!\r\n'):
        raise ValueError("checkout or tool path has unsupported cmd metacharacters")
    suffix = " --confirm-receive-only-console-ready" if stage == "launch" else ""
    command = f'""{XSDB}" "{TCL}" --{stage} {CUSTODY}{suffix}"'
    return f'"{os.environ["ComSpec"]}" /d /s /c {command}'


def live_worker(run):
    request = json.loads((run / "request.json").read_text(encoding="utf-8"))
    stage = request["stage"]
    if LOCK.read_text(encoding="ascii").strip() != run.name:
        raise ValueError("run does not own the active marker")
    with (run / "worker.pid").open("x", encoding="ascii") as pid:
        pid.write(f"{os.getpid()}\n")
    status = {"stage": stage, "runner_pid": os.getpid(), "status": "RUNNING"}
    record(run, "state.json", status)
    child = uart = None
    try:
        verify_local_tools()
        if stage == "launch":
            load = BASE / request["load_run"]
            verify_previous(load)
            with (load / "launch-claimed").open("x", encoding="ascii") as claim:
                claim.write(run.name + "\n")
            uart_started = time.monotonic()
            uart = open_child(["pwsh", "-NoProfile", "-File", str(UART), "-CaptureSeconds",
                               str(UART_SECONDS), "-CapturePath", str(run / "uart.raw.log")],
                              run / "uart.log")
            status["uart_pid"] = uart.pid
            record(run, "state.json", status)
            end = time.monotonic() + 10
            while "RECEIVE_ONLY_READY " not in text(run / "uart.log"):
                if uart.poll() is not None or time.monotonic() >= end:
                    raise TimeoutError("receive-only UART readiness unavailable")
                time.sleep(0.2)
            if uart.poll() is not None:
                raise RuntimeError("receive-only UART was no longer active")
        limit = XSDB_SECONDS[stage]
        environment = dict(os.environ, W0_SMP_RUN_DIR=run.as_posix(),
                           W0_SMP_DEADLINE_MS=str(int((time.time() + limit) * 1000)))
        child = open_child(xsdb_command(stage), run / "xsdb.log", env=environment)
        status["xsdb_wrapper_pid"] = child.pid
        record(run, "state.json", status)
        status["xsdb_exit"] = deadline_wait(child, run / "xsdb.log", total=limit,
                                            idle=IDLE_SECONDS, peer=uart)
        verify_stage(run, stage, status["xsdb_exit"])
        if uart is not None:
            remaining = uart_started + UART_SECONDS + 5 - time.monotonic()
            status["uart_exit"] = deadline_wait(uart, run / "uart.log", total=remaining)
            digest = sha(run / "uart.raw.log")
            if (status["uart_exit"] != 0 or
                text(run / "uart.log").splitlines().count(f"OBSERVED_SMP_UART_ONLY sha256={digest}") != 1):
                raise ValueError("receive-only UART lacks the matching same-boot receipt")
            status["uart_sha256"] = digest
        status["status"] = "PASS"
        record(run, "result.json", status)
        LOCK.unlink()
        return 0
    except Exception as error:
        # A TCF operation may still be outstanding. Inhibit subsequent Tcl
        # operations when it returns. Do not terminate a client or server.
        (run / "abort").touch(exist_ok=True)
        status.update(status="BLOCKED", reason=str(error),
                      xsdb_client_exit_unconfirmed=child is not None and child.poll() is None,
                      hardware_quiescence_unconfirmed=True)
        record(run, "result.json", status)
        return 2


def start(stage, load_run):
    if os.name != "nt":
        raise ValueError("the detached launcher expects Windows")
    if stage == "launch":
        if not load_run or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{12}", load_run):
            raise ValueError("--load-run must be a successful run ID")
        verify_previous(BASE / load_run)
    elif load_run:
        raise ValueError("--load-run is only valid for launch")
    verify_local_tools()
    BASE.mkdir(parents=True, exist_ok=True)
    run = BASE / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:12])
    with LOCK.open("x", encoding="ascii") as lock:
        lock.write(run.name + "\n")
    run.mkdir()
    record(run, "request.json", {"stage": stage, "load_run": load_run})
    try:
        child = open_child([sys.executable, "-B", str(Path(__file__).resolve()), "--worker", run.name],
                           run / "runner.log",
                           creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    except OSError as error:
        record(run, "result.json", {"stage": stage, "status": "BLOCKED", "reason": str(error)})
        raise
    print(f"STARTED pid={child.pid} run={run}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stage", choices=("load", "launch"))
    mode.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--load-run")
    parser.add_argument("--confirm-prior-session-cleared", action="store_true")
    args = parser.parse_args()
    try:
        if args.worker:
            if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{12}", args.worker):
                raise ValueError("invalid run ID")
            return live_worker(BASE / args.worker)
        if not args.confirm_prior_session_cleared:
            raise ValueError("owner must confirm exclusive custody and that the previous debug action is clear")
        return start(args.stage, args.load_run)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
