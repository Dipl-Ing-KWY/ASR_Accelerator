#!/usr/bin/env python3
"""One read-only cold W0 verification or offline evidence review."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from run_w0_smp_retry import LOCK as SMP_LAUNCH_LOCK
from run_w0_smp_retry import ROOT, XSDB, XSDB_SOURCE, XSDB_SOURCE_SHA256, open_child, record, sha, verify_stage
import check_w0_resource_boot as live_resources
import stage_w0_resource_review as resource
from w0_boot_worksheet import verified_bytes


HERE = Path(__file__).resolve().parent
TCL = HERE / "w0_board_readonly.tcl"
LIVE_LOCK = ROOT / "build/w0-board-batch.active"
COLD = ("session", "boot", "release", "clock", "identity", "idle", "irq-source")
EVIDENCE = ("smp", "ps-clock", "cold-pl", "current-cold", "resource-dt", "linux-ccf", "linux-irq", "linux-pool", "dma")
RESOURCES = (*live_resources.GROUPS, "dma")
CONSENT = "--confirm-exclusive-cold-jtag-sd-absent"
HANDOFF = ROOT / "reports/P7-003/20261204-v06-08-ffn3-board-handoff"
SMP_RUN = ROOT / "build/w0-smp-detached/20261204-223634-0a86563e0771"
COLD_LOG = resource.BOARD / "cold-pl.ap0-identity-idle.20261204-232606071.log"
COLD_TCL = resource.BOARD / "w0-ap0-identity-idle.tcl"
CLOCK_LOG = resource.BOARD / "smp-linux-clock.20261204-223718204.log"
CURRENT_COLD = ROOT / "build/w0-board-batch-cold-20261204-234059825"
OBSERVATION = ROOT / "build/w0-resource-review-01/resource-review.dtb"
SCENARIOS = ("pass", "idle-mismatch", "clock-mismatch", "release-mismatch", "transport-error", "timeout")


def item(state, reason):
    return {"status": state, "reason": reason}


def expand(requested):
    selected = set(requested)
    if selected & {"idle", "irq-source"}:
        selected.add("identity")
    if "identity" in selected:
        selected.update(("release", "clock"))
    if selected & {"release", "clock"}:
        selected.add("boot")
    return [group for group in COLD if group in selected | {"session"}]


def verify_live_inputs(*, owned_smp_run=None):
    if SMP_LAUNCH_LOCK.exists() and (owned_smp_run is None or
                                    SMP_LAUNCH_LOCK.read_text(encoding="ascii").strip() != owned_smp_run):
        raise ValueError("a separate SMP launch has an active or unresolved lock")
    if not XSDB.is_file() or sha(XSDB_SOURCE) != XSDB_SOURCE_SHA256:
        raise ValueError("reviewed installed XSDB unavailable")
    server = XSDB.parent / "unwrapped/win64.o/hw_server.exe"
    if sha(server) != "b1a161f04e02478fe983ad3500648b8f41db2e302a14638880d236402d8374e0":
        raise ValueError("installed hw_server hash differs")
    for path in (COLD_LOG, COLD_TCL, resource.BOARD / "identity/run26-navigator_ps.hwh"):
        verified_bytes(path, resource.INPUTS[path])
    helper = (HERE / "w0_cold_pl_witness.tcl").read_bytes().replace(b"\r\n", b"\n")
    if resource.sha256(helper) != "4ab56b4cb85ff0c7c5490fe95d8a90019973fbe202f33c27d21cd5ab9899a8a3":
        raise ValueError("cold helper differs from the reviewed copy")


def child_command(args, selected):
    if args.mode == "fixture":
        fixture = ROOT / "tests/dma/board/w0_board_batch_fixture.py"
        return [sys.executable, "-B", str(fixture), str(TCL), args.scenario, CONSENT, *selected]
    verify_live_inputs()
    return windows_command(XSDB, TCL, selected)


def windows_command(launcher, script, selected, *, consent=CONSENT):
    shell = os.environ["ComSpec"]
    if any(re.search(r'["%&|<>^!\r\n]', str(path)) for path in (shell, launcher, script)):
        raise ValueError("unsupported Windows command path")
    arguments = " ".join((consent, *selected))
    return f'"{shell}" /d /s /c ""{launcher}" "{script}" {arguments}"'


def decode_cold(log, selected, code, timeout):
    results = {}
    duplicates = False
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in lines:
        match = re.fullmatch(r"W0_BATCH (\S+) (PASS|FAIL|SKIP) (.+)", line)
        if match:
            name, state, reason = match.groups()
            if name in results or name not in COLD:
                duplicates = True
            results[name] = item(state, reason)
    complete = (not timeout and code == 0 and not duplicates and set(results) == set(COLD)
                and lines.count("W0_BATCH_END") == 1 and lines[-1] == "W0_BATCH_END")
    for name in COLD:
        if name not in selected:
            results[name] = item("SKIP", "unselected")
        elif name not in results:
            results[name] = item("SKIP", "no completed check")
    results["runner"] = item("PASS", "one completed session") if complete else item(
        "FAIL", "deadline expired; preserve PID and session" if timeout else "no clean terminal receipt; review raw log")
    return results, complete


def cold(args, out, requested):
    selected = expand(requested)
    command = child_command(args, selected)
    if args.mode == "cold":
        with LIVE_LOCK.open("x", encoding="utf-8") as lock:
            lock.write(f"output={out}\n")
    log = out / "raw.log"
    try:
        child = open_child(command, log, **({"creationflags": subprocess.CREATE_NO_WINDOW}
                                            if os.name == "nt" else {}))
    except OSError:
        if args.mode == "cold":
            LIVE_LOCK.unlink()
        raise
    pending = {"mode": args.mode, "requested": requested, "executed": selected, "pid": child.pid,
               "positive_attestation": False, "raw_log": log.name, "batch_tcl_sha256": sha(TCL)}
    record(out, "receipt.json", {**pending, "state": "RUNNING"})
    print(f"PID {child.pid} | {log}", flush=True)
    expired = False
    try:
        code = child.wait(timeout=args.timeout)
    except subprocess.TimeoutExpired:
        expired = True
        code = None
    results, complete = decode_cold(log, selected, code, expired)
    if complete and args.mode == "cold":
        LIVE_LOCK.unlink()
    return {**pending, "state": "COMPLETE" if complete else "INCOMPLETE", "child_exit": code,
            "timeout": expired, "raw_sha256": sha(log) if complete else None, "checks": results}


def uart_review(uart, log_path):
    with log_path.open("wb") as log:
        # ReviewLog keeps the existing entry point strictly file-only.
        proc = subprocess.run([shutil.which("pwsh") or "powershell", "-NoProfile", "-File",
                               str(HERE / "capture_w0_smp_uart.ps1"), "-ReviewLog", str(uart)],
                              stdout=log, stderr=subprocess.STDOUT, timeout=15)
    if proc.returncode:
        raise ValueError("saved UART parser refused the boot witness")


def evidence(out, requested):
    manifest = {ROOT / path: digest for digest, path in
                (line.split(None, 1) for line in (HANDOFF / "artifacts.sha256").read_text().splitlines())}

    def saved(path, digest=None):
        data = verified_bytes(path, digest or manifest[path])
        (out / path.name).write_bytes(data)
        return data

    def smp():
        result = json.loads(saved(SMP_RUN / "result.json"))
        saved(SMP_RUN / "xsdb.log")
        uart = SMP_RUN / "uart.witness.snapshot.log"
        saved(uart)
        if (result.get("status"), result.get("uart_exit"), result.get("uart_sha256")) != ("PASS", 0, manifest[uart]):
            raise ValueError("saved SMP result or UART link differs")
        verify_stage(SMP_RUN, "launch", result.get("xsdb_exit"))
        uart_review(uart, out / "smp-parser.log")
        return "historical SMP boot, both CPUs executed"

    def clock():
        text = saved(CLOCK_LOG).decode("utf-8")
        if text.splitlines().count("OBSERVED_FCLK0_PS_REGISTER_ONLY target=APU space=AP0 ctrl=00300600 "
                                   "pll=00036000 lock=0000003f gate=00000000 nominal_hz=99999999") != 1:
            raise ValueError("post-SMP nominal PS-register receipt differs")
        return "historical post-SMP register snapshot, nominal 99999999 Hz"

    def pl():
        text = saved(COLD_LOG, resource.INPUTS[COLD_LOG]).decode("utf-8")
        saved(COLD_TCL, resource.INPUTS[COLD_TCL])
        rows = text.splitlines()
        expected = [f"W0_AP0_CHECK_WORD address=43c400{offset} value={value}" for offset, value in (
            ("00", "4d4a5631"), ("04", "f6060002"), ("08", "f6064001"), ("0c", "00000001"),
            ("14", "00000000"), ("18", "00000000"), ("48", "00000000"), ("4c", "00000000"),
            ("60", "00010000"))]
        if (rows.count("OBSERVED_COLD_W0_AP0_IDENTITY_IDLE no_dma_no_admission") != 1
                or [row for row in rows if row.startswith("W0_AP0_CHECK_WORD ")] != expected):
            raise ValueError("cold AP0 receipt is incomplete")
        return "separate cold PL session, nine pinned pre-Linux words"

    def dt():
        actual = saved(OBSERVATION, "458857c3f73321406d53aaa12aebbb22487549e8e8f7c31c80c5fd18c8964b72")
        base = resource.SMP / "direct-smp-diag.dtb"
        initrd = resource.SMP / "initrd.cpio.gz"
        hwh = resource.BOARD / "identity/run26-navigator_ps.hwh"
        resource.route_ranges(verified_bytes(hwh, resource.INPUTS[hwh]))
        resource.verify(verified_bytes(base, resource.INPUTS[base]), actual,
                        len(verified_bytes(initrd, resource.INPUTS[initrd])))
        return "offline DT only, SPI31 level-high and no-map 0ffc0000-0fffffff"

    def current_cold():
        receipt_hash = "3d8d7767d0624defe9f4e90155603a7991a115bab86760a278024bf256195afd"
        raw_hash = "6151a8d20b9c753927bd5e315bd0cd8800622da8f4e103d03991cebe5cff3354"
        metadata = verified_bytes(CURRENT_COLD / "receipt.json", receipt_hash)
        (out / "current-cold-receipt.json").write_bytes(metadata)
        receipt = json.loads(metadata)
        raw = verified_bytes(CURRENT_COLD / "raw.log", raw_hash)
        log = out / "current-cold.log"
        log.write_bytes(raw)
        checks, complete = decode_cold(log, COLD, receipt.get("child_exit"), receipt.get("timeout"))
        if (receipt.get("positive_attestation") is not False or receipt.get("raw_sha256") != raw_hash
                or not complete or checks != receipt.get("checks")
                or any(result["status"] != "PASS" for result in checks.values())):
            raise ValueError("current cold batch receipt differs")
        return "actual one-connection cold batch, all seven groups passed"

    checks = {"smp": smp, "ps-clock": clock, "cold-pl": pl, "current-cold": current_cold, "resource-dt": dt}
    results = {}
    for name in EVIDENCE:
        if name not in requested:
            results[name] = item("SKIP", "unselected")
        elif name == "dma":
            results[name] = item("SKIP", "unsupported by this non-submitting entry point")
        elif name not in checks:
            results[name] = item("SKIP", "prerequisite-blocked; needs exact observer module and same-boot resource receipt")
        else:
            try:
                results[name] = item("PASS", checks[name]())
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                results[name] = item("FAIL", str(error))
    return {"mode": "evidence", "state": "COMPLETE", "positive_attestation": False, "checks": results}


def resources(out, requested, bundle, uart):
    raw = uart.read_bytes()
    capture = out / "resource-uart.log"
    capture.write_bytes(raw)
    results = {name: item("SKIP", "unselected") for name in RESOURCES}
    if "dma" in requested:
        results["dma"] = item("SKIP", "unsupported by this non-submitting entry point")
    enabled = set(requested) - {"dma"}
    console_layout = None
    if enabled:
        try:
            text = raw.decode("utf-8").replace("\r\n", "\n")
            witness = live_resources.smp_witness(text)
            console_layout = "known-printk-interleaving" if witness.group("mmio") is not None else "contiguous"
            results["resource-smp"] = item("PASS", "both CPUs executed in this UART capture")
        except ValueError as error:
            results["resource-smp"] = item("FAIL", str(error))
        enabled.discard("resource-smp")
    if enabled and results["resource-smp"]["status"] == "PASS":
        try:
            digest = live_resources.bound_fdt(bundle)
            fields, iomem = live_resources.within_boot(text, digest, witness)
            results["resource-fdt"] = item("PASS", "same-boot raw FDT hash and owner absence")
        except (OSError, ValueError, KeyError) as error:
            results["resource-fdt"] = item("FAIL", str(error))
        enabled.discard("resource-fdt")
        if results["resource-fdt"]["status"] == "PASS":
            checks = {"linux-ccf": (live_resources.check_clock, (fields,)),
                      "linux-irq": (live_resources.check_irq, (fields,)),
                      "linux-pool": (live_resources.check_pool, (text, fields, iomem))}
            for name in RESOURCES:
                if name in enabled:
                    check, params = checks[name]
                    try:
                        check(*params)
                        results[name] = item("PASS", "same-boot observation consistent")
                    except ValueError as error:
                        results[name] = item("FAIL", str(error))
            enabled.clear()
    for name in enabled:
        results[name] = item("SKIP", "same-boot prerequisite failed")
    return {"mode": "resources", "state": "COMPLETE", "positive_attestation": False,
            "raw_sha256": resource.sha256(raw), "console_layout": console_layout, "checks": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("cold", "evidence", "fixture", "resources"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--group", action="append", help="repeat to select named groups")
    parser.add_argument(CONSENT, action="store_true", dest="confirm")
    parser.add_argument("--scenario", choices=SCENARIOS)
    parser.add_argument("--fixture-timeout", type=float)
    parser.add_argument("--resource-bundle", type=Path)
    parser.add_argument("--uart-log", type=Path)
    args = parser.parse_args()
    groups = {"evidence": EVIDENCE, "resources": RESOURCES}.get(args.mode, COLD)
    requested = args.group or list(groups)
    if set(requested) - set(groups) or len(requested) != len(set(requested)):
        parser.error(f"choose unique groups from {', '.join(groups)}")
    if args.confirm != (args.mode == "cold") or (args.mode != "fixture" and
                                                 (args.scenario or args.fixture_timeout is not None)):
        parser.error("explicit custody is required only for cold mode; fixture options are fixture-only")
    if args.mode == "resources":
        if not all(path and path.resolve().is_relative_to(ROOT / "build")
                   for path in (args.resource_bundle, args.uart_log)):
            parser.error("resources requires --resource-bundle and --uart-log inside this checkout's build")
    elif args.resource_bundle or args.uart_log:
        parser.error("resource inputs require resources mode")
    args.scenario = args.scenario or "pass"
    args.timeout = args.fixture_timeout if args.fixture_timeout is not None else 35
    if not 0 < args.timeout <= 35:
        parser.error("deadline must be positive and no greater than 35 seconds")
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "build"):
        parser.error("output must be a fresh directory under this checkout's build")
    try:
        out.mkdir()
    except OSError as error:
        parser.exit(2, f"BLOCKED: {error}\n")
    try:
        if args.mode == "resources":
            receipt = resources(out, requested, args.resource_bundle, args.uart_log)
        else:
            receipt = evidence(out, requested) if args.mode == "evidence" else cold(args, out, requested)
    except (OSError, ValueError, KeyError) as error:
        receipt = {"mode": args.mode, "state": "INCOMPLETE", "positive_attestation": False,
                   "checks": {"runner": item("FAIL", str(error)), **{
                       name: item("SKIP", "runner preflight blocked") for name in groups}}}
    record(out, "receipt.json", receipt)
    for name, result in receipt["checks"].items():
        print(f'{result["status"]:4} {name:13} {result["reason"]}')
    print(out / "receipt.json")
    return int(any(row["status"] == "FAIL" for row in receipt["checks"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
