#!/usr/bin/env python3
"""Komma only. One durable, non-submitting W0 SMP resource boot."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

import check_w0_resource_boot as observation
import run_w0_board_batch as batch
import run_w0_smp_retry as retry


HERE = Path(__file__).resolve().parent
TCL = HERE / "w0_resource_launch.tcl"
BUNDLE = retry.ROOT / "build/w0-resource-boot-final-01"
CONSENT = "--confirm-current-exclusive-ddr-jtag-no-sd"
TARGET_SECONDS = 185
CAPTURE_SECONDS = 240
WAIT_MARKER = "RESOURCE_PA_VERIFIED_AWAIT_HOST"
TAIL_MARKER = "OBSERVED_CPU0_ONLY_TAIL_DONE pc=0000e3e4 cpu1_reset_clock_unchanged"
RESUME_MARKER = "OBSERVED_CPU0_RESUME_REQUESTED"
RELEASE = retry.ROOT / "build/w0-ram-board-preflight/cold-release-readonly.20261204-231022630.log"
PINS = {
    RELEASE.parent / "resource-cold-state-only.20261205-001030515.log":
        "2bec522927235ac7675714b7737cf8e8452cb4fe46d4b004f74b6d41b826d6c8",
    RELEASE: "a91d22839d0f3f02df982bd718be50432dd1473aa126a7dfb78485525a2f4ddc",
    RELEASE.parent / "pl/w0-run26-review.bit": "7445626b2862c291bc3069688743cd9f1011f3e0c569e70b2c7aa1f8389b09e4",
    batch.CURRENT_COLD / "receipt.json": "3d8d7767d0624defe9f4e90155603a7991a115bab86760a278024bf256195afd",
    batch.CURRENT_COLD / "raw.log": "6151a8d20b9c753927bd5e315bd0cd8800622da8f4e103d03991cebe5cff3354",
}
ADDRESSES = {"zImage": "0a100000", "resource-observe.dtb": "0b000000", "initrd.cpio.gz": "0b010000"}


def verify_local(owned=None, *, owner=None):
    retry.verify_local_tools()
    batch.verify_live_inputs(owned_smp_run=owned)
    if batch.LIVE_LOCK.exists():
        raise ValueError("a separate read-only board batch retains a session fence")
    for path, digest in PINS.items():
        if retry.sha(path) != digest:
            raise ValueError(f"cold-session evidence differs: {path.name}")
    for path, digest in ((TCL, "be48adea337222efba0bf404b1ef9c06d2dff9f80f02f400cfe4ffc0b252afea"),
                         (HERE / "w0_board_readonly.tcl", "3717b4e072988583d7fa7ffeb2561b719216785c1e257f2077cb3c051ce902a5")):
        normalized = path.read_bytes().replace(b"\r\n", b"\n")
        if batch.resource.sha256(normalized) != digest:
            raise ValueError(f"reviewed Tcl hash mismatch: {path.name}")
    if owner:
        return owner.payloads
    observation.bound_fdt(BUNDLE)
    entries = json.loads((BUNDLE / "manifest.json").read_bytes())["artifacts"]
    return {name: (addr, entries[name]["bytes"], entries[name]["sha256"]) for name, addr in ADDRESSES.items()}


def command():
    return batch.windows_command(retry.XSDB, TCL, [], consent=CONSENT)


def require_readback(run, payloads, *, after_resume=False):
    lines = retry.text(run / "xsdb.log").splitlines()
    pending = [TAIL_MARKER, WAIT_MARKER]
    terminal = [RESUME_MARKER, "RESOURCE_XSDB_END"]
    counts = [lines.count(marker) for marker in terminal]
    if (any(line.startswith("BLOCKED:") or "Invalid context" in line for line in lines) or
            counts != ([1, 1] if after_resume else [0, 0])):
        raise ValueError("XSDB did not preserve the one-entry boundary")
    markers = pending + (terminal if after_resume else [])
    if ([line for line in lines if line in markers] != markers or
            [line for line in lines if line.startswith("W0_BATCH ")] !=
            [f"W0_BATCH {name} PASS checked" for name in batch.COLD]):
        raise ValueError("cold, tail or PA gate receipts are missing or out of order")
    transfers = [i for i, line in enumerate(lines) if line.startswith("PA_READBACK ")]
    if not transfers or not lines.index(TAIL_MARKER) < min(transfers) <= max(transfers) < lines.index(WAIT_MARKER):
        raise ValueError("readback receipts outside the guarded transfer phase")
    retry.verify_readbacks(run, payloads)


def worker(run, owner=None):
    if retry.LOCK.read_text(encoding="ascii").strip() != run.name:
        raise ValueError("worker does not own the active marker")
    with (run / "worker.pid").open("x", encoding="ascii") as file:
        file.write(f"{os.getpid()}\n")
    diagnostic = owner is not None and owner.diagnostic
    status = {"status": "RUNNING", "positive_attestation": None if owner else False, "runner_pid": os.getpid()}
    if diagnostic:
        status.update(profile=owner.request["stage"], job_permit=False, run=run.name)
    retry.record(run, "state.json", status)
    child = uart = None
    granted = False
    try:
        payloads = verify_local(run.name, owner=owner)
        source = owner.sources if owner else {name: BUNDLE / name for name in payloads}
        capture_seconds = 330 if owner else CAPTURE_SECONDS
        (run / "inputs").mkdir()
        for name in payloads:
            shutil.copyfile(source[name], run / "inputs" / name)
        raw_uart = run / "uart.raw.log"
        uart_log = run / "uart.log"
        uart_started = time.monotonic()
        uart_options = ["-OneJobRun", run.name] if owner and not diagnostic else []
        uart = retry.open_child(["pwsh", "-NoProfile", "-File", str(retry.UART), "-CaptureSeconds",
                                 str(capture_seconds), "-CapturePath", str(raw_uart), *uart_options], uart_log)
        status["uart_pid"] = uart.pid
        retry.record(run, "state.json", status)
        if retry.deadline_wait(uart, uart_log, total=10, ready=lambda: retry.text(uart_log).splitlines().count(
                f"RECEIVE_ONLY_READY {raw_uart}") == 1) is not None or not raw_uart.is_file() or uart.poll() is not None:
            raise RuntimeError("receive-only UART did not confirm readiness")
        target_started = time.monotonic()
        env = dict(os.environ, W0_SMP_RUN_DIR=run.as_posix(),
                   W0_SMP_DEADLINE_MS=str(int((time.time() + TARGET_SECONDS) * 1000)))
        xsdb_log = run / "xsdb.log"
        if owner:
            env.update(owner.stage_transfers(run, payloads))
        child = retry.open_child(owner.command() if owner else command(), xsdb_log, env=env)
        status["xsdb_wrapper_pid"] = child.pid
        retry.record(run, "state.json", status)
        if retry.deadline_wait(child, xsdb_log, total=TARGET_SECONDS, idle=retry.IDLE_SECONDS, peer=uart,
                               ready=lambda: WAIT_MARKER in retry.text(xsdb_log).splitlines()) is not None:
            raise RuntimeError("XSDB exited before the independent PA gate")
        require_readback(run, payloads)
        if diagnostic:
            owner.verify_pre_entry(run)
        if (uart.poll() is not None or child.poll() is not None or
                time.monotonic() - target_started >= TARGET_SECONDS or (run / "abort").exists()):
            raise RuntimeError("expired receiver or target before CPU0 entry")
        # Publish only a complete token, so the Tcl cannot see a partial write.
        with (run / "allow-entry.tmp").open("x", encoding="ascii") as grant:
            grant.write(run.name + "\n")
        (run / "allow-entry.tmp").rename(run / "allow-entry")
        granted = True
        status["entry_granted"] = True
        retry.record(run, "state.json", status)
        status["xsdb_exit"] = retry.deadline_wait(child, xsdb_log,
            total=TARGET_SECONDS - (time.monotonic() - target_started), idle=retry.IDLE_SECONDS, peer=uart)
        if status["xsdb_exit"] != 0:
            raise RuntimeError("XSDB exited without a clean CPU0 resume")
        require_readback(run, payloads, after_resume=True)
        if owner:
            return owner.finish(run, uart, status, uart_started + capture_seconds)
        status["uart_exit"] = retry.deadline_wait(uart, uart_log,
            total=uart_started + CAPTURE_SECONDS + 5 - time.monotonic())
        status["uart_sha256"] = retry.sha(raw_uart)
        receipt_log = f'OBSERVED_SMP_UART_ONLY sha256={status["uart_sha256"]}'
        if status["uart_exit"] or retry.text(uart_log).splitlines().count(receipt_log) != 1:
            raise ValueError("receive-only UART lacks a bounded SMP receipt")
        result = batch.resources(run, list(batch.RESOURCES), BUNDLE, raw_uart)
        retry.record(run, "resources.json", result)
        if any(result["checks"][group]["status"] != "PASS" for group in observation.GROUPS):
            raise ValueError("same-boot resource evidence did not pass; inspect resources.json")
        status["status"] = "PASS"
        retry.record(run, "result.json", status)
        retry.LOCK.unlink()
        return 0
    except Exception as error:
        # The target may be executing or a debugger transaction may still be pending.
        (run / "abort").touch(exist_ok=True)
        status.update(status="BLOCKED", reason=str(error), entry_granted=granted,
                      xsdb_client_exit_unconfirmed=child is not None and child.poll() is None)
        retry.record(run, "result.json", status)
        return 2


def start():
    if os.name != "nt":
        raise ValueError("the detached launcher expects Windows")
    verify_local()
    retry.BASE.mkdir(parents=True, exist_ok=True)
    run = retry.BASE / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:12])
    with retry.LOCK.open("x", encoding="ascii") as lock:
        lock.write(run.name + "\n")
    run.mkdir()
    retry.record(run, "request.json", {"stage": "resource-only-smp", "positive_attestation": False})
    try:
        child = retry.open_child([sys.executable, "-B", str(Path(__file__).resolve()), "--worker", run.name],
                                 run / "runner.log",
                                 creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    except OSError as error:
        retry.record(run, "result.json", {"status": "BLOCKED", "reason": str(error)})
        raise
    print(f"STARTED pid={child.pid} run={run}", flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(CONSENT, dest="confirm", action="store_true")
    modes.add_argument("--worker", help=argparse.SUPPRESS)
    modes.add_argument("--inspect-run")
    args = parser.parse_args()
    try:
        if args.confirm:
            return start()
        name = args.worker or args.inspect_run
        if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{12}", name):
            raise ValueError("invalid resource run ID")
        run = retry.BASE / name
        request = json.loads((run / "request.json").read_bytes())
        if request != {"stage": "resource-only-smp", "positive_attestation": False}:
            raise ValueError("wrong detached request")
        if args.worker:
            return worker(run)
        for name in ("result.json", "state.json", "request.json"):
            if (run / name).is_file():
                print(retry.text(run / name).strip())
                return 0
        raise ValueError("no resource run receipt")
    except (OSError, ValueError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
