#!/usr/bin/env python3
"""Offline positive/negative fixtures for the P4-005 AWK log oracle."""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CHECKER = Path(__file__).with_name("check_p4_005_projection_replay.awk")
RUN_ID = "fixture_20261125"


def fixture():
    digest = lambda c: c * 64
    vectors, manifest, validation = digest("b"), digest("c"), digest("d")
    segment = {"out_tx": digest("e"), "out_gold": digest("f"),
               "ffn3_tx": digest("1"), "ffn3_gold": digest("2")}
    terminal = [
        f"ASR_P4_005_REPLAY {RUN_ID} OUT block=1 shape=1 work=0 in=38920 out=256 actual=256 armed=1 start=1 tx=1 rx=1 m6=1 golden=1 guards=1 pass=1",
        f"ASR_P4_005_REPLAY {RUN_ID} FFN3 block=2 shape=1 work=0 in=10248 out=256 actual=256 armed=1 start=1 tx=1 rx=1 m6=1 golden=1 guards=1 pass=1",
        f"ASR_P4_005_REPLAY {RUN_ID} ABORT projection=ffn3 armed=1 start=1 tx_issued=0 aborted=1 halted=1 local_reset=1 poison=1 pass=1",
        f"ASR_P4_005_REPLAY {RUN_ID} RETRY projection=ffn3 block=2 shape=1 work=0 in=10248 out=256 actual=256 armed=1 start=1 tx=1 rx=1 m6=1 golden=1 guards=1 pass=1",
        f"ASR_P4_005_REPLAY {RUN_ID} FINAL_STOP halted=1 local_reset=1 callbacks_drained=1 buffers_freed=1 pass=1",
        f"ASR_P4_005_REPLAY {RUN_ID} PASS",
    ]
    trace = []

    def add(record_type, **fields):
        trace.append(f"ASR_P4_005_REPLAY_TRACE {RUN_ID} {record_type} " +
                     " ".join(f"{key}={value}" for key, value in fields.items()))

    add("VECTOR", firmware="asr/p4_005_projection_replay_v1.bin", bytes=49680,
        sha256=vectors, sha256_impl="kernel_private:" + digest("a"),
        manifest_sha256=manifest, validation_sha256=validation,
        out_tx_sha256=segment["out_tx"], out_golden_sha256=segment["out_gold"],
        ffn3_tx_sha256=segment["ffn3_tx"], ffn3_golden_sha256=segment["ffn3_gold"])
    add("DT", consumer="/amba/projection@43c00000", tx="/amba_pl/dma@40400000/0/0",
        rx="/amba_pl/dma@40400000/1/1", names="0,1", compatible=1,
        resource_ret=0, addrwidth="0/32", lengthwidth="0/16", sg=0)
    add("DT", child="mm2s", tx=1, rx=0, width="0/64", dre=0)
    add("DT", child="s2mm", tx=0, rx=1, width="0/64", dre=0)
    ids = dict(ip="4d365359", abi="80000001", build="f6000004", config="f6000304")
    zero_regs = dict.fromkeys("status irq enable block shape work host expect_in expect_out active in out error hi_before lo hi_after".split(), "00000000")
    for _ in range(3):
        add("RESET_STATE", **ids, **zero_regs)
    add("IDENTITY", fixture="f6000500", **ids, reset_state=1)
    for _ in range(2):
        add("READY", tx_cr="00005000", rx_cr="00005000", tx_sr="00000001", rx_sr="00000001")

    sequence = 0
    for tag in (1, 2, 3, 4):
        epoch, in_bytes = (2 if tag == 4 else 1), (38920 if tag == 1 else 10248)
        common = dict(epoch=epoch, tag=tag)
        add("CASE", **common, **{"in": in_bytes, "out": 256}, begin_ns=tag * 100,
            budget_ms=50 if tag == 3 else 2000)
        add("CONFIG", **common, block=f"{1 if tag == 1 else 2:08x}", shape="00000001",
            work="00000000", **{"in": in_bytes, "out": 256}, irq_enable=7, ns=tag * 100 + 1)
        add("ARM", **common, cr="00005001", sr="00000000", addr="12345678",
            btt=288, expected_addr="12345678", expected_btt=288, ns=tag * 100 + 2)
        add("START", **common, active=f"{tag:08x}", status="00000001", ns=tag * 100 + 3)
        if tag == 3:
            add("DEADLINE", **common, ns=tag * 100 + 5, tx_issued=0)
            add("ABORT", tag=3, status="00000008", rx_callback=0)
            continue
        add("TX_BEGIN", **common, ns=tag * 100 + 4)
        cookie = tag * 10
        add("TX_ISSUE", **common, cookie=cookie, ns=tag * 100 + 5)
        for event in ("TX", "RX", "PL"):
            sequence += 1
            if event != "PL":
                add("EVENT", kind=event, **common, seq=sequence, ns=1000 + sequence,
                    cookie=cookie + (event == "RX"), valid=1, result=0, duplicate=0)
            else:
                add("EVENT", kind="PL", **common, seq=sequence, ns=1000 + sequence,
                    irq="00000001", status="00000002", error="00000000",
                    **{"in": in_bytes, "out": 256})
        add("COMPLETE", **common, tx_sr="00000002", rx_sr="00000002", actual=256,
            irq="00000001", irq_state="00000002", irq_tag=f"{tag:08x}",
            status="00000002", **{"in": in_bytes, "out": 256})
    for _ in range(2):
        add("STOP", tx_cr="00000000", tx_sr="00000001", rx_cr="00000000",
            rx_sr="00000001", terminate_tx=0, terminate_rx=0)
        add("RESET", before="f6000500", asserted="f6000501", released="f6000500")
    return terminal, trace, (vectors, manifest, validation, segment)


def run(checker, terminal_path, trace_path, hashes, array_side):
    vectors, manifest, validation, segment = hashes
    awk = shutil.which("gawk") or shutil.which("awk")
    if not awk:
        raise RuntimeError("awk/gawk is required")
    args = [awk, "-v", f"array_side={array_side}", "-v", f"run_id={RUN_ID}", "-v", f"expected_vectors={vectors}",
            "-v", f"expected_manifest={manifest}", "-v", f"expected_validation={validation}",
            "-v", f"out_tx={segment['out_tx']}", "-v", f"out_gold={segment['out_gold']}",
            "-v", f"ffn3_tx={segment['ffn3_tx']}", "-v", f"ffn3_gold={segment['ffn3_gold']}",
            "-f", str(checker), str(terminal_path), str(trace_path)]
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, help="retain generated fixtures and logs here")
    parser.add_argument("--checker", type=Path, default=CHECKER,
                        help="checker file to exercise; defaults to the live source checker")
    parser.add_argument("--array-side", type=int, choices=(8, 16), default=8)
    args = parser.parse_args()
    terminal, trace, hashes = fixture()
    actual, wrong_actual = "256", "255"
    if args.array_side == 16:
        substitutions = {
            "in=38920": "in=77832", "in=10248": "in=20488", "out=256": "out=1024",
            "actual=256": "actual=1024", "btt=288": "btt=1056", "bytes=49680": "bytes=100368",
            "lengthwidth=0/16": "lengthwidth=0/17", "f6000500": "f6001000", "f6000501": "f6001001",
            "f6000004": "f6000010", "f6000304": "f6000310",
            "p4_005_projection_replay_v1.bin": "navigator_16x16_projection_replay_v1.bin",
        }
        for before, after in substitutions.items():
            terminal = [line.replace(before, after) for line in terminal]
            trace = [line.replace(before, after) for line in trace]
        actual, wrong_actual = "1024", "1023"
    work = args.output_dir or Path(tempfile.mkdtemp(prefix="p4_005_parser_"))
    work.mkdir(parents=True, exist_ok=True)
    marker = work / "terminal.log"
    raw = work / "trace.log"
    marker.write_text("\n".join(terminal) + "\n", encoding="ascii")
    raw.write_text("\n".join(trace) + "\n", encoding="ascii")
    checker = args.checker.resolve()
    accepted = run(checker, marker, raw, hashes, args.array_side)
    (work / "accepted.log").write_text(accepted.stdout, encoding="utf-8")
    if accepted.returncode:
        raise SystemExit("valid fixture rejected:\n" + accepted.stdout)

    bad_marker = terminal.copy()
    bad_marker[0] = bad_marker[0].replace(f"actual={actual}", f"actual={wrong_actual}")
    negative_marker = work / "terminal.bad.log"
    negative_marker.write_text("\n".join(bad_marker) + "\n", encoding="ascii")
    rejected = run(checker, negative_marker, raw, hashes, args.array_side)
    (work / "negative_marker.log").write_text(rejected.stdout, encoding="utf-8")
    if not rejected.returncode:
        raise SystemExit("invalid terminal fixture was accepted")

    bad_trace = trace.copy()
    bad_trace[0] = bad_trace[0].replace("out_golden_sha256=" + hashes[3]["out_gold"],
                                        "out_golden_sha256=" + "0" * 64)
    negative_trace = work / "trace.bad.log"
    negative_trace.write_text("\n".join(bad_trace) + "\n", encoding="ascii")
    rejected = run(checker, marker, negative_trace, hashes, args.array_side)
    (work / "negative_hash.log").write_text(rejected.stdout, encoding="utf-8")
    if not rejected.returncode:
        raise SystemExit("invalid byte-hash fixture was accepted")
    if args.array_side == 16:
        rejected = run(checker, marker, raw, hashes, 8)
        (work / "negative_profile.log").write_text(rejected.stdout, encoding="utf-8")
        if not rejected.returncode:
            raise SystemExit("16x16 trace was accepted with 8x8 profile")
    print("PASS: accepted marker/trace fixture; rejected bad result and bad golden SHA")
    print(f"evidence: {work.resolve()}")


if __name__ == "__main__":
    main()
