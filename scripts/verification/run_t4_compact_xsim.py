#!/usr/bin/env python3
"""Run the independent T4 compact W4 work oracle through the M7/M8 RTL."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def words_hex(data: bytes, word_bytes: int, destination: Path) -> int:
    if len(data) % word_bytes:
        raise ValueError(f"unaligned fixture byte length: {destination}")
    count = len(data) // word_bytes
    with destination.open("w", encoding="ascii", newline="\n") as stream:
        for offset in range(0, len(data), word_bytes):
            stream.write(f"{int.from_bytes(data[offset:offset+word_bytes], 'little'):0{word_bytes*2}x}\n")
    return count


def make_directed_fixture(k_total: int, poison_padding: bool) -> tuple[bytes, bytes, dict]:
    """Independent synthetic odd-N31 packet including signed -8 and +7."""
    m_valid, n_valid, za = 5, 31, 123
    packet = bytearray(bytes([za]) + bytes(7))
    for k0 in range(0, k_total, 64):
        kv = min(64, k_total - k0)
        a = bytearray([0x9B if poison_padding else za] * 1024)
        b = bytearray([0xDD if poison_padding else 0] * 1024)
        for row in range(m_valid):
            for q in range(kv):
                a[row * 64 + q] = (row * 29 + (k0 + q) * 17 + 31) & 0xFF
        for q in range(kv):
            for col in range(n_valid):
                code = (col * 5 + (k0 + q) * 3 + 8) & 0xF
                offset = q * 16 + col // 2
                if col & 1:
                    b[offset] = (b[offset] & 0x0F) | (code << 4)
                else:
                    b[offset] = (b[offset] & 0xF0) | code
        packet += a + b
    golden = bytearray()
    for row in range(m_valid):
        for col in range(n_valid):
            total = 0
            for q in range(k_total):
                a = (row * 29 + q * 17 + 31) & 0xFF
                code = (col * 5 + q * 3 + 8) & 0xF
                weight = code - 16 if code & 8 else code
                total += (a - za) * weight
            golden += int(total).to_bytes(4, "little", signed=True)
    if len(packet) != 8 + 2048 * ((k_total + 63)//64) or len(golden) != 620:
        raise AssertionError("bad directed fixture lengths")
    codes = {(col * 5 + q * 3 + 8) & 0xF for col in range(n_valid) for q in range(k_total)}
    if not {0x8, 0x7}.issubset(codes):
        raise AssertionError("directed fixture missed W4 extrema")
    return bytes(packet), bytes(golden), {"work_id": 1, "m0": 0, "n0": 0, "m_valid": m_valid,
        "n_valid": n_valid, "k": k_total, "za": za, "tx_bytes": len(packet),
        "rx_bytes": len(golden), "tx_offset": 0, "rx_offset": 0}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-root", type=Path, default=Path("."))
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--golden", type=Path, required=True)
    ap.add_argument("--ledger", type=Path, required=True)
    ap.add_argument("--constants", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--stress", action="store_true")
    ap.add_argument("--directed-only", action="store_true")
    ap.add_argument("--directed-k", type=int, choices=(1,63,64,65), action="append")
    ap.add_argument("--poison-padding", action="store_true")
    args = ap.parse_args()
    root = args.source_root.resolve()
    input_path, golden_path, ledger_path = (p.resolve() for p in (args.input, args.golden, args.ledger))
    constants = args.constants.resolve()
    out = args.out.resolve()
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    if sha(input_path) != ledger["input_sha256"]:
        raise ValueError("independent input fixture SHA-256 mismatch")
    if sha(golden_path) != ledger["golden_sha256"]:
        raise ValueError("independent golden fixture SHA-256 mismatch")
    tx, gold = input_path.read_bytes(), golden_path.read_bytes()
    if len(tx) != 1_179_840 or len(gold) != 49_152 or len(ledger["works"]) != 24:
        raise ValueError("unexpected frozen T4 fixture dimensions")

    if args.directed_only:
        tx, golden_for_hex, rows = bytearray(), bytearray(), []
        ks = args.directed_k or [65]
        for work_id, k_total in enumerate(ks, start=1):
            payload, expected, row = make_directed_fixture(k_total, args.poison_padding)
            row.update(work_id=work_id, tx_offset=len(tx), rx_offset=len(golden_for_hex))
            rows.append(row)
            tx.extend(payload)
            golden_for_hex.extend(expected)
            golden_for_hex.extend(bytes((-len(expected)) % 8))
        fixture_mode = f"synthetic K{ks} N31 M5, extrema and odd tail; poison_padding={args.poison_padding}"
    else:
        rows = ledger["works"]
        golden_for_hex = gold
        fixture_mode = "frozen independent 24-work T4 bundle"
    out.mkdir(parents=True, exist_ok=False)
    packet_words = words_hex(tx, 8, out / "packet.hex")
    golden_words = words_hex(golden_for_hex, 8, out / "golden.hex")
    if not args.directed_only and (packet_words != 147_480 or golden_words != 6_144):
        raise ValueError("unexpected converted fixture word count")
    with (out / "works.txt").open("w", encoding="ascii", newline="\n") as schedule:
        for ordinal, row in enumerate(rows, start=1):
            if not args.directed_only and (row["tx_bytes"] != 8 + 2_048 * ((row["k"] + 63) // 64) or row["rx_bytes"] != 2_048):
                raise ValueError(f"work length mismatch in ledger: {row}")
            schedule.write("%d %d %d %d %d %d %d %d %d %d\n" % (
                row.get("work_id", ordinal), row["m0"], row["n0"], row.get("m_valid", 16),
                row.get("n_valid", 32), row["k"], row["tx_offset"] // 8,
                row["tx_bytes"] // 8, row["rx_offset"] // 8, row["za"]
            ))

    rtl_data = root / "pl/rtl/dataflow"
    rtl_compute = root / "pl/rtl/compute"
    tb = root / "pl/tb/dataflow/tb_t4_compact_work_replay.sv"
    sources = [constants] + [rtl_data / f"{name}.sv" for name in (
        "tile_ram", "operand_reader", "m7_projection_feed", "m7_projection_feed_overlap",
        "result_store", "axis_tx_packer", "m7_projection_work")]
    sources += sorted(rtl_compute.glob("*.sv")) + [tb]
    for source in sources:
        if not source.is_file():
            raise FileNotFoundError(source)

    compile_cmd = ["xvlog", "-sv", *map(str, sources)]
    elaborate_cmd = ["xelab", "tb_t4_compact_work_replay", "-s", "t4_replay",
                     "-timescale", "1ns/1ps"]
    sim_cmd = ["xsim", "t4_replay", "-runall", "--testplusarg", f"packet={out/'packet.hex'}",
               "--testplusarg", f"gold={out/'golden.hex'}", "--testplusarg", f"schedule={out/'works.txt'}"]
    if args.stress:
        sim_cmd += ["--testplusarg", "STRESS"]
    execution = {
        "task": "T4 compact W4 work replay",
        "source_commit": subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
        "w4_compact": True,
        "stress": args.stress,
        "fixture_mode": fixture_mode,
        "work_count": len(rows),
        "fixture_sha256": {"input": sha(input_path), "golden": sha(golden_path), "ledger": sha(ledger_path),
                           "constants": sha(constants)},
        "source_sha256": {str(p): sha(p) for p in sources},
        "runner_sha256": sha(Path(__file__).resolve()),
        "commands": [],
    }
    steps = [(compile_cmd, "xvlog.log"), (elaborate_cmd, "xelab.log"), (sim_cmd, "simulation.stdout.log")]
    for cmd, logfile in steps:
        with (out / logfile).open("w", encoding="utf-8", newline="\n") as stream:
            bat = shutil.which(cmd[0] + ".bat")
            if not bat:
                raise FileNotFoundError(f"{cmd[0]}.bat is not on PATH")
            if cmd[0] == "xsim":
                command_line = (f'{bat} t4_replay -runall --testplusarg "packet=packet.hex" '
                                '--testplusarg "gold=golden.hex" --testplusarg "schedule=works.txt"' +
                                f' --testplusarg "work_count={len(rows)}"' +
                                (' --testplusarg "STRESS"' if args.stress else ''))
            else:
                command_line = subprocess.list2cmdline([bat, *cmd[1:]])
            proc = subprocess.run(["cmd.exe", "/d", "/s", "/c", command_line],
                                  cwd=out, stdout=stream, stderr=subprocess.STDOUT, text=True)
        execution["commands"].append({"argv": cmd, "cwd": str(out), "exit_code": proc.returncode,
                                      "cmdline": command_line, "log": logfile})
        (out / "execution.json").write_text(json.dumps(execution, indent=2) + "\n", encoding="utf-8")
        if proc.returncode:
            return proc.returncode
    log = (out / "simulation.stdout.log").read_text(encoding="utf-8", errors="replace")
    work_lines = [line for line in log.splitlines() if line.startswith("PASS T4_WORK ")]
    complete = [line for line in log.splitlines() if line.startswith("PASS T4_COMPLETE ")]
    if len(work_lines) != len(rows) or len(complete) != 1 or "$finish called" not in log:
        return 1
    print(complete[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
