#!/usr/bin/env python3
"""Independently validate the Navigator 16x16 candidate packet and Golden bundle."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper

ROOT = Path(__file__).resolve().parents[2]
SOURCE_MODEL = ROOT / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx"
SOURCE_CAPTURE = ROOT / "reports/P1-005/20261123-dual-projection/raw/capture_final.npz"
SOURCE_TABLE = ROOT / "reports/P1-005/20261123-dual-projection/logical_work_table.json"
EXPECTED = {
    "out": {"node": "/out/MatMul_quant", "m": 32, "k": 2432, "n": 192,
            "tx": 77832, "rx": 1024, "works": 24},
    "ffn3": {"node": "/feed_forward3/out_proj/MatMul_quant", "m": 32, "k": 640, "n": 192,
             "tx": 20488, "rx": 1024, "works": 24},
}
TILE = 16
KTILE = 64
AXIS_BYTES = 8
SLOT_ALIGNMENT = 64


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def source_operands(model_path: Path, capture_path: Path):
    model = onnx.load(model_path)
    inits = {x.name: numpy_helper.to_array(x) for x in model.graph.initializer}
    nodes = {x.name: x for x in model.graph.node}
    cap = np.load(capture_path)
    result = {}
    for name, cfg in EXPECTED.items():
        node = nodes[cfg["node"]]
        # Existing P1-005 capture keys use out_a/out_za/out_y and ffn_a/ffn_za/ffn_y.
        prefix = "out" if name == "out" else "ffn"
        a = cap[f"{prefix}_a"]
        za = cap[f"{prefix}_za"]
        y = cap[f"{prefix}_y"]
        b = inits[node.input[1]]
        a_shape = (1, 32, cfg["k"]) if name == "out" else (32, 1, cfg["k"])
        y_shape = (1, 32, 192) if name == "out" else (32, 1, 192)
        require(a.shape == a_shape and a.dtype == np.uint8, f"{name}: captured A shape/dtype")
        require(za.shape == () and za.dtype == np.uint8, f"{name}: captured Za shape/dtype")
        require(b.shape == (cfg["k"], 192) and b.dtype == np.int8, f"{name}: original B shape/dtype")
        require(y.shape == y_shape and y.dtype == np.int32, f"{name}: captured Y shape/dtype")
        # Independent wide-integer oracle: use only frozen captured A/Za and original ONNX B.
        oracle = (a.reshape(32, cfg["k"]).astype(np.int64) - int(za)) @ b.astype(np.int64)
        require(np.array_equal(oracle, y.reshape(32, 192).astype(np.int64)), f"{name}: P1-005 capture differs from INT64 oracle")
        require(int(oracle.min()) >= -(1 << 31) and int(oracle.max()) < (1 << 31), f"{name}: INT32 range")
        result[name] = (a.reshape(32, cfg["k"]), int(za), b, oracle.astype(np.int32))
    return result


def reconstruct_work(a: np.ndarray, za: int, b: np.ndarray, w: dict, k: int) -> bytes:
    """Reconstruct the TX packet from independent tensors and coordinates."""
    m0, n0, mv, nv = (int(w[x]) for x in ("m0", "n0", "m_valid", "n_valid"))
    packet = bytearray([za] + [0] * 7)
    for k0 in range(0, k, KTILE):
        kv = min(KTILE, k - k0)
        # A physical [16,64], padding invalid rows with Za and invalid K with Za.
        for r in range(TILE):
            for q in range(KTILE):
                packet.append(int(a[m0 + r, k0 + q]) if r < mv and q < kv else za)
        # B physical [64,16], padding invalid K/N with zero.
        for q in range(KTILE):
            for c in range(TILE):
                packet.append(int(b[k0 + q, n0 + c]) & 0xff if q < kv and c < nv else 0)
    return bytes(packet)


def validate_schedule(name: str, schedule: dict, tx: bytes, rx: bytes, tensors):
    cfg = EXPECTED[name]
    a, za, b, y = tensors
    require(schedule.get("gemm") == {"m": cfg["m"], "k": cfg["k"], "n": cfg["n"]}, f"{name}: GEMM dimensions")
    tile = schedule.get("tile", {})
    require(tile in ({"m": TILE, "k": KTILE, "n": TILE}, {"rows": TILE, "cols": TILE, "k": KTILE}), f"{name}: tile dimensions")
    require(schedule.get("axis_bytes") == AXIS_BYTES, f"{name}: AXIS width")
    require(len(schedule.get("works", [])) == cfg["works"], f"{name}: expected 24 works")
    tx_cursor = 0
    rx_cursor = 0
    seen = set()
    for wid, w in enumerate(schedule["works"]):
        m0, n0, mv, nv = (int(w[x]) for x in ("m0", "n0", "m_valid", "n_valid"))
        coord = (m0, n0)
        expected_coord = (wid // 12 * TILE, wid % 12 * TILE)
        require(w["work_id"] == wid and coord == expected_coord and coord not in seen, f"{name}: work order/identity {wid}")
        seen.add(coord)
        require((mv, nv) == (TILE, TILE), f"{name}: valid tile extent")
        expected_packet = reconstruct_work(a, za, b, w, cfg["k"])
        require(len(expected_packet) == cfg["tx"], f"{name}: computed packet length")
        require(w["input_bytes"] == cfg["tx"] and w["output_bytes"] == cfg["rx"], f"{name}: schedule byte lengths")
        require(w["slice_count"] == cfg["k"] // KTILE, f"{name}: slice count")
        require(w["tx_slot_offset"] == tx_cursor, f"{name}: TX offset")
        slot_bytes = int(w["tx_slot_bytes"])
        require(slot_bytes == ((cfg["tx"] + SLOT_ALIGNMENT - 1) // SLOT_ALIGNMENT) * SLOT_ALIGNMENT, f"{name}: TX slot size")
        packet_slice = tx[tx_cursor:tx_cursor + cfg["tx"]]
        require(packet_slice == expected_packet, f"{name}: packet differs from capture/original B at work {wid}")
        require(not any(tx[tx_cursor + cfg["tx"]:tx_cursor + slot_bytes]), f"{name}: nonzero TX slot padding at work {wid}")
        # Segment descriptors are checked against the physical packet layout.
        segments = w.get("segments")
        require(isinstance(segments, list) and len(segments) == 1 + 2 * (cfg["k"] // KTILE), f"{name}: segment table length")
        require(segments[0].get("role") == "PARAM" and segments[0].get("byte_offset") == 0 and segments[0].get("payload_bytes") == 1 and segments[0].get("storage_bytes") == 8, f"{name}: PARAM segment")
        for s in range(cfg["k"] // KTILE):
            sa, sb = segments[1 + 2 * s:3 + 2 * s]
            off = 8 + s * 2 * TILE * KTILE
            require((sa.get("role"), sa.get("slice_id"), sa.get("byte_offset"), sa.get("payload_bytes"), sa.get("storage_bytes"), sa.get("physical_dims"), sa.get("valid_dims"), sa.get("pad_rule")) == ("A", s, off, 1024, 1024, [16, 64], [16, 64], "za"), f"{name}: A segment {s}")
            require((sb.get("role"), sb.get("slice_id"), sb.get("byte_offset"), sb.get("payload_bytes"), sb.get("storage_bytes"), sb.get("physical_dims"), sb.get("valid_dims"), sb.get("pad_rule")) == ("B", s, off + 1024, 1024, 1024, [64, 16], [64, 16], "zero"), f"{name}: B segment {s}")
        plan = [dict(src=r * nv * 4, dst=((m0 + r) * cfg["n"] + n0) * 4, length=nv * 4) for r in range(mv)]
        require(w.get("copy_plan") == plan, f"{name}: copy plan {wid}")
        expected_out = y[m0:m0 + mv, n0:n0 + nv].astype("<i4").tobytes(order="C")
        require(rx[rx_cursor:rx_cursor + cfg["rx"]] == expected_out, f"{name}: RX golden differs from INT64 oracle at work {wid}")
        rx_cursor += cfg["rx"]
        tx_cursor += slot_bytes
    require(tx_cursor == len(tx), f"{name}: TX file length/trailing data")
    require(rx_cursor == len(rx), f"{name}: RX file length/trailing data")


def as_hex_bytes(path: Path, values: bytes) -> None:
    path.write_text("".join(f"{x:02x}\n" for x in values), encoding="ascii", newline="\n")


def file_snapshot(paths: list[Path]) -> dict[str, str]:
    return {p.resolve().as_posix(): sha(p) for p in paths}


def git_head() -> str:
    p = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    return p.stdout.strip() if p.returncode == 0 else "unavailable"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-dir", type=Path, required=True, help="validated 16x16 candidate bundle")
    parser.add_argument("--capture", type=Path, default=SOURCE_CAPTURE)
    parser.add_argument("--model", type=Path, default=SOURCE_MODEL)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--software-only", action="store_true", help="stop after independent tensor/packet/golden checks and emit RTL fixtures")
    parser.add_argument("--broadcast-operands", action="store_true")
    parser.add_argument("--mac-pipeline", action="store_true")
    args = parser.parse_args()
    out = args.output_dir.resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("output directory must be fresh")
    out.mkdir(parents=True, exist_ok=True)
    candidate = args.candidate_dir.resolve()
    manifest_path = candidate / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    require(manifest.get("scope") == "opt_in_navigator_16x16_candidate" and manifest.get("deployable") is False,
            "candidate manifest scope/deployable")
    require(manifest.get("projection_count") == 2 and manifest.get("schedule_work_rows") == 48,
            "candidate manifest work count")
    require(manifest["blocks"][0]["name"] == "p1" and manifest["blocks"][1]["name"] == "p2",
            "candidate manifest projection order")
    control = json.loads((candidate / "control_profile.json").read_text(encoding="utf-8"))
    control_works = control.get("works", [])
    require(len(control_works) == 48, "control profile row count")
    for block_id, name, input_bytes in ((1, "OUT", 77832), (2, "FFN3", 20488)):
        selected = [w for w in control_works if w.get("block_id") == block_id]
        require(len(selected) == 24 and all(w.get("shape_id") == 1 and w.get("expect_in_bytes") == input_bytes
                                           and w.get("expect_out_bytes") == 1024 for w in selected),
                f"{name}: M6 selector rows/byte sizes")
    const_pkg = candidate / "generated/p1006_reference_constants.sv"
    m6_pkg = candidate / "control/m6_control_params_pkg.sv"
    require("TILE_M=16" in const_pkg.read_text(encoding="ascii") and "TILE_N=16" in const_pkg.read_text(encoding="ascii"),
            "generated p1006 constants are not 16x16")
    result = {"task_id": "P4-006", "status": "PASS", "deployable": False,
              "manifest_sha256": sha(manifest_path),
              "host": platform.platform(), "python": sys.version,
              "snapshot": {"git_head": git_head(), "code": {}},
              "inputs": {}, "software": {}}
    spec_paths = [ROOT / "docs/spec/implementation/M8_16X16_ARRAY_CANDIDATE.md",
                  ROOT / "docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md",
                  ROOT / "docs/spec/implementation/M6_P4_004_PROJECTION_CORE.md",
                  ROOT / "docs/spec/implementation/M7_8X8_RESULT_TX.md",
                  ROOT / "docs/verification/TEST_PLAN.md"]
    rtl_paths = [ROOT / "pl/rtl/integration/navigator_projection_core.sv",
                 ROOT / "pl/rtl/control/axil_frontend.sv", ROOT / "pl/rtl/control/register_file.sv",
                 ROOT / "pl/rtl/control/control_counters.sv", ROOT / "pl/rtl/control/work_validator.sv",
                 ROOT / "pl/rtl/control/work_sequencer.sv", ROOT / "pl/rtl/control/event_irq.sv",
                 ROOT / "pl/rtl/control/accelerator_control_top.sv",
                 ROOT / "pl/rtl/dataflow/m7_projection_feed.sv", ROOT / "pl/rtl/dataflow/tile_ram.sv",
                 ROOT / "pl/rtl/dataflow/operand_reader.sv", ROOT / "pl/rtl/dataflow/result_store.sv",
                 ROOT / "pl/rtl/dataflow/axis_tx_packer.sv", ROOT / "pl/rtl/dataflow/m7_projection_work.sv",
                 ROOT / "pl/rtl/compute/compute_engine_top.sv", ROOT / "pl/rtl/compute/systolic_array.sv"]
    own_paths = [Path(__file__).resolve(), ROOT / "pl/tb/integration/tb_navigator_16x16_replay.sv", const_pkg, m6_pkg]
    snapshot_paths = spec_paths + rtl_paths + own_paths
    result["snapshot"]["code"] = file_snapshot(snapshot_paths)
    result["inputs"] = {str(p.resolve()): sha(p) for p in (manifest_path, args.capture, args.model, SOURCE_TABLE,
                                                               candidate / "control_profile.json", candidate / "p1/schedule.json",
                                                               candidate / "p1/input_packets.bin", candidate / "p1/output_packets.bin",
                                                               candidate / "p2/schedule.json", candidate / "p2/input_packets.bin",
                                                               candidate / "p2/output_packets.bin")}
    tensors = source_operands(args.model, args.capture)
    for name, cfg in EXPECTED.items():
        block = args.candidate_dir / ("p1" if name == "out" else "p2")
        schedule_path, tx_path, rx_path = block / "schedule.json", block / "input_packets.bin", block / "output_packets.bin"
        for p in (schedule_path, tx_path, rx_path):
            result["inputs"][str(p.resolve())] = sha(p)
        schedule = json.loads(schedule_path.read_text(encoding="utf-8"))
        tx, rx = tx_path.read_bytes(), rx_path.read_bytes()
        validate_schedule(name, schedule, tx, rx, tensors[name])
        result["software"][name] = {"status": "PASS", "work_count": cfg["works"], "tx_packet_bytes_each": cfg["tx"],
                                     "rx_golden_bytes_each": cfg["rx"], "tx_bytes_compared": len(tx),
                                     "rx_bytes_compared": len(rx), "copy_rows_compared": cfg["works"] * TILE,
                                     "golden_source": "P1-005 frozen capture plus original ONNX initializer; int64 direct-centered GEMM"}
    # Full software check above is independent of the RTL. Feed four representative
    # works (upper-left/lower-right for each projection) through real M6/M7/M8.
    fixture_defs = [("out", 0, 1), ("ffn3", 0, 2)]
    packet_image, golden_values = bytearray(), []
    sim_fixtures = []
    for name, wid, block_id in fixture_defs:
        sub = candidate / ("p1" if name == "out" else "p2")
        schedule = json.loads((sub / "schedule.json").read_text(encoding="utf-8"))
        work = schedule["works"][wid]
        tx = (sub / "input_packets.bin").read_bytes()
        rx = (sub / "output_packets.bin").read_bytes()
        poff, goff = len(packet_image), wid * 1024
        packet_image += tx[work["tx_slot_offset"]:work["tx_slot_offset"] + work["input_bytes"]]
        golden_values.extend(struct.unpack("<256i", rx[goff:goff + 1024]))
        sim_fixtures.append({"packet_offset": poff, "golden_offset": len(golden_values) - 256,
                             "packet_bytes": work["input_bytes"], "block_id": block_id, "work_id": wid})
    packet_hex, golden_hex = out / "packet.hex", out / "gold.hex"
    as_hex_bytes(packet_hex, bytes(packet_image))
    golden_hex.write_text("".join(f"{v & 0xffffffff:08x}\n" for v in golden_values), encoding="ascii", newline="\n")

    result["rtl_fixtures"] = sim_fixtures
    result["outputs"] = {p.name: sha(p) for p in (packet_hex, golden_hex)}
    result_path = out / "software_result.json"
    result["commands"] = [sys.executable, *sys.argv]
    result_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out / "software_result.sha256").write_text(sha(result_path) + "  software_result.json\n", encoding="ascii")
    if args.software_only:
        print(json.dumps({"status": "PASS", "manifest_sha256": result["manifest_sha256"],
                          "software": result["software"], "evidence": str(result_path)}, indent=2))
        return 0

    sources = [const_pkg, m6_pkg, ROOT / "pl/tb/integration/tb_navigator_16x16_replay.sv", *rtl_paths]
    iverilog = "iverilog"
    exe = out / "navigator_16x16_replay.vvp"
    top = "tb_navigator_16x16_replay"
    compile_cmd = [iverilog, "-g2012", "-s", top, f"-P{top}.BROADCAST_OPERANDS={int(args.broadcast_operands)}",
                   f"-P{top}.MAC_PIPELINE={int(args.mac_pipeline)}", "-o", str(exe), *map(str, sources)]
    comp = subprocess.run(compile_cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, check=False)
    (out / "compile.log").write_text(comp.stdout, encoding="utf-8")
    require(comp.returncode == 0, "Icarus compile failed; see compile.log")
    sim_cmd = ["vvp", str(exe), "+packet=" + str(packet_hex).replace("\\", "/"),
               "+gold=" + str(golden_hex).replace("\\", "/"), "+count=2"]
    for i, f in enumerate(sim_fixtures):
        sim_cmd += [f"+p{i}={f['packet_offset']}", f"+g{i}={f['golden_offset']}",
                    f"+n{i}={f['packet_bytes']}", f"+b{i}={f['block_id']}", f"+w{i}={f['work_id']}"]
    sim = subprocess.run(sim_cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, check=False)
    (out / "simulation.log").write_text(sim.stdout, encoding="utf-8")
    require(sim.returncode == 0 and "PASS Navigator 16x16 replay" in sim.stdout,
            "Icarus simulation failed; see simulation.log")
    result["rtl"] = {"status": "PASS", "selected_works": sim_fixtures,
                      "broadcast_operands": args.broadcast_operands, "mac_pipeline": args.mac_pipeline,
                      "compile_command": compile_cmd, "compile_exit_code": comp.returncode,
                      "simulation_command": sim_cmd, "simulation_exit_code": sim.returncode,
                      "checks": ["OUT_0 and FFN3_0 selected by M6", "16x16 1024-byte output", "three-cycle AXIS backpressure",
                                 "M6 counters/IRQ/selector IDs", "early TLAST rejection", "coordinated reset/restart",
                                 "ABORT commit suppresses new AXIS beat"]}
    require(result["snapshot"]["code"] == file_snapshot(snapshot_paths), "source/spec snapshot changed during verification")
    result["outputs"] = {p.name: sha(p) for p in (packet_hex, golden_hex, out / "compile.log", out / "simulation.log", exe)}
    result["commands"] = [sys.executable, *sys.argv]
    result_path = out / "software_result.json"
    result_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out / "software_result.sha256").write_text(sha(result_path) + "  software_result.json\n", encoding="ascii")
    print(json.dumps({"status": result["status"], "software": result["software"], "rtl": result["rtl"],
                      "evidence": str(result_path)}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise
