#!/usr/bin/env python3
"""Root-only detached cold SMP owner boot, with a separate one-shot UART permit."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

import check_w0_one_job as checker
import review_w0_one_job_owner as review
import run_w0_resource_target as resource


retry = resource.retry
TCL = resource.HERE / "w0_owner_launch.tcl"
CONSENT = "--confirm-fresh-exclusive-owner-cold-jtag-no-sd"
FDT = "reference-one-job.dtb"


def matching_sha(path, expected):
    if not re.fullmatch(r"[a-f0-9]{64}", expected or "") or retry.sha(path) != expected:
        raise ValueError(f"unapproved or changed {path.name}")


def decode(raw):
    return raw.decode("utf-8").replace("\r\n", "\n")


def verify_pending(raw, expected):
    text = decode(raw)
    boundary, virq = checker.ready(text, *expected)
    if text[boundary:].strip() or any(token in text for token in (checker.RETIRED, checker.GOLDEN, checker.EXIT)):
        raise ValueError("unexpected console input or output after the pending prompt")
    return virq


class Owner:
    def __init__(self, request):
        directory = Path(request["link"]).resolve()
        if not directory.is_relative_to(retry.ROOT / "build"):
            raise ValueError("staged link evidence must be under checkout build/")
        if review.review.sha256(TCL.read_bytes().replace(b"\r\n", b"\n")) != "d51308c3a3ed4c51fee0b0c2eb46450c7d4279ac2d813a7443ca8a70af88d28b":
            raise ValueError("owner Tcl differs from the reviewed script")
        self.request = request
        plan_path = directory / "owner-launch-review.json"
        matching_sha(plan_path, request["review_sha256"])
        plan = json.loads(plan_path.read_bytes())
        if plan != json.loads(json.dumps(review.linked(directory, review.userspace("tar.exe"), plan["attestation_sha256"]))):
            raise ValueError("actual owner build differs from the independently approved review")
        self.sources = {"zImage": directory / "zImage", FDT: review.BUNDLE / FDT,
                        "initrd.cpio.gz": review.BUNDLE / "initrd.cpio.gz"}
        self.payloads = {name: plan["payloads"][name] for name in review.PAYLOADS}
        self.expected = (self.payloads[FDT][2], review.REGION[0], review.REGION[0])

    def command(self):
        return resource.batch.windows_command(retry.XSDB, TCL, [], consent=CONSENT)

    def stage_transfers(self, run, payloads):
        plan = run / "owner-pa.txt"
        with plan.open("x", encoding="ascii", newline="\n") as file:
            for name, (addr, size, digest) in payloads.items():
                file.write(f"{name} {addr} {size} {digest}\n")
        return {"W0_OWNER_PA_SHA256": retry.sha(plan)}

    def finish(self, run, uart, status, deadline):
        raw = run / "uart.raw.log"
        log = run / "uart.log"
        ready_deadline = min(time.monotonic() + 45, deadline)
        while time.monotonic() < ready_deadline and uart.poll() is None and not (run / "abort").exists():
            snapshot = raw.read_bytes()
            if "ASR_W0_ONE_STOPPED" in decode(snapshot):
                raise ValueError("owner stopped before confirmation")
            if (checker.PROMPT + "\n") in decode(snapshot):
                break
            time.sleep(0.2)
        else:
            raise TimeoutError("no complete owner prompt before deadline")
        virq = verify_pending(snapshot, self.expected)
        saved = run / "owner-ready.uart"
        with saved.open("xb") as file:
            file.write(snapshot)
        ready = {"status": "AWAIT_EXPLICIT_CONFIRMATION", "run": run.name,
                 "review_sha256": self.request["review_sha256"], "snapshot_sha256": retry.sha(saved),
                 "confirm_before_epoch": int(time.time() + 80), "fdt": self.expected[0],
                 "pool_phys": self.expected[1], "dma_base": self.expected[2], "virq": virq, "hwirq": 63,
                 "nominal_hz": 99999999, "ccf_hz": 99999999, "build": "f6060002", "abi": 1}
        retry.record(run, "owner-ready.json", ready)
        while time.monotonic() < deadline and uart.poll() is None:
            current = decode(raw.read_bytes())
            if (checker.EXIT + "\n") in current:
                checker.verify(current, *self.expected)
                (run / "owner-capture-done").touch(exist_ok=False)
                break
            if "ASR_W0_ONE_STOPPED" in current:
                raise ValueError("one-shot PID 1 stopped; retain quarantine, no retry")
            time.sleep(0.2)
        status["uart_exit"] = retry.deadline_wait(uart, log, total=deadline - time.monotonic() + 5)
        status["uart_sha256"] = retry.sha(raw)
        lines = retry.text(log).splitlines()
        if (status["uart_exit"] or lines.count(f"OWNER_UART_TOKEN_SENT {run.name}") != 1
                or lines.count(f'OWNER_UART_CLOSED sha256={status["uart_sha256"]}') != 1
                or not (run / "owner-send-once").is_file() or not raw.read_bytes().startswith(snapshot)):
            raise ValueError("one-shot UART token/capture receipt is absent or uncertain")
        checker.verify(decode(raw.read_bytes()), *self.expected)
        status.update(status="PASS", review_sha256=self.request["review_sha256"],
                      owner_ready_sha256=retry.sha(run / "owner-ready.json"),
                      generation=1, golden_int32=6144, read_bytes=143360,
                      write_bytes=24576, hwirq=63, virq=virq, irq_quiesced=True, cpu_acquired=True)
        retry.record(run, "result.json", status)
        # Keep the live owner session fenced even after a successful job.
        return 0


def confirm(run, ready_sha):
    if (retry.LOCK.read_text(encoding="ascii").strip() != run.name
            or (run / "abort").exists() or (run / "result.json").exists()):
        raise ValueError("run has no live confirmation boundary")
    report = run / "owner-ready.json"
    matching_sha(report, ready_sha)
    data = json.loads(report.read_bytes())
    if data["run"] != run.name or time.time() >= data["confirm_before_epoch"]:
        raise ValueError("explicit owner confirmation is late or names another run")
    snapshot = run / "owner-ready.uart"
    matching_sha(snapshot, data["snapshot_sha256"])
    raw = (run / "uart.raw.log").read_bytes()
    if not raw.startswith(snapshot.read_bytes()) or verify_pending(
            raw, (data["fdt"], data["pool_phys"], data["dma_base"])) != data["virq"]:
        raise ValueError("pending console changed")
    # Claim once and publish atomically. No retry after an uncertain UART write.
    with (run / "owner-confirm.lock").open("x", encoding="ascii") as file:
        file.write(ready_sha + "\n")
    with (run / "owner-permit.tmp").open("x", encoding="ascii", newline="\n") as file:
        file.write(f"{run.name} {data['confirm_before_epoch']}\n")
    (run / "owner-permit.tmp").rename(run / "owner-send-once")


def launch(request):
    if os.name != "nt":
        raise ValueError("the detached launcher expects Windows")
    resource.verify_local(owner=Owner(request))
    retry.BASE.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:12]
    with retry.LOCK.open("x", encoding="ascii") as file:
        file.write(name + "\n")
    run = retry.BASE / name
    run.mkdir()
    retry.record(run, "request.json", request)
    try:
        child = retry.open_child([sys.executable, "-B", str(Path(__file__).resolve()), "--worker", name],
                             run / "runner.log",
                                 creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    except OSError as error:
        retry.record(run, "result.json", {"status": "BLOCKED", "reason": str(error)})
        raise
    print(f"STARTED pid={child.pid} run={run}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(CONSENT, dest="start", action="store_true")
    modes.add_argument("--confirm-one-job")
    modes.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--link", type=Path)
    parser.add_argument("--review-sha256")
    parser.add_argument("--ready-sha256")
    args = parser.parse_args()
    try:
        if args.start:
            if args.link is None:
                raise ValueError("private owner link evidence is required")
            launch({"stage": "owner-one-job", "link": str(args.link.resolve()),
                    "review_sha256": args.review_sha256})
            return 0
        name = args.worker or args.confirm_one_job
        if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{12}", name):
            raise ValueError("invalid owner run ID")
        run = retry.BASE / name
        request = json.loads((run / "request.json").read_bytes())
        if request["stage"] != "owner-one-job":
            raise ValueError("wrong detached request")
        if args.worker:
            try:
                owner = Owner(request)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                retry.record(run, "result.json", {"status": "BLOCKED", "reason": str(error)})
                return 2
            return resource.worker(run, owner)
        confirm(run, args.ready_sha256)
        print(f"QUEUED ONE CONFIRMATION run={name}; wait for result.json")
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
