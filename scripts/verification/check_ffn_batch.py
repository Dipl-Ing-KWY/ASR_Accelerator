#!/usr/bin/env python3
"""Independently validate the 37-node FFN output projection bundle and replay M6/M7/M8 representatives."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CANDIDATE = ROOT / "build/tests/ffn-batch-candidate"
DEFAULT_MODEL = ROOT / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx"
FROZEN_MODEL_SHA256 = "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"
INVENTORY_PATH = ROOT / "reports/P7-002/20261126-gemm-mapping-audit/inventory.json"
FROZEN_INVENTORY_SHA256 = "0a2e498cda580b5c0a6a3f48b2dbb70d5c2f330bd43c09f47401721a92347f06"
SPEC_FILES = [
    "docs/spec/implementation/M3_FFN_BATCH_CANDIDATE.md",
    "docs/spec/implementation/M6_P4_004_PROJECTION_CORE.md",
    "docs/spec/implementation/M7_8X8_RESULT_TX.md",
    "docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md",
    "docs/verification/TEST_PLAN.md",
]
RTL_FILES = [
    "pl/rtl/integration/navigator_projection_core.sv",
    "pl/rtl/control/axil_frontend.sv", "pl/rtl/control/register_file.sv",
    "pl/rtl/control/control_counters.sv", "pl/rtl/control/work_validator.sv",
    "pl/rtl/control/work_sequencer.sv", "pl/rtl/control/event_irq.sv",
    "pl/rtl/control/accelerator_control_top.sv",
    "pl/rtl/dataflow/m7_projection_feed.sv", "pl/rtl/dataflow/tile_ram.sv",
    "pl/rtl/dataflow/operand_reader.sv", "pl/rtl/dataflow/result_store.sv",
    "pl/rtl/dataflow/axis_tx_packer.sv", "pl/rtl/dataflow/m7_projection_work.sv",
    "pl/rtl/compute/compute_engine_top.sv", "pl/rtl/compute/systolic_array.sv",
]
TILE_M, TILE_K, TILE_N, AXIS_BYTES, SLOT_ALIGN = 8, 64, 8, 8, 64


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def expected_node_order(model: onnx.ModelProto, expanded: bool = False,
                        inventory_path: Path = INVENTORY_PATH, linear_pos: bool = False) -> list[str]:
    nodes = [n.name for n in model.graph.node]
    out = "/out/MatMul_quant"
    ffn3 = "/feed_forward3/out_proj/MatMul_quant"
    ffn3_next = "/feed_forward3/out_proj_1/MatMul_quant"
    selected = [name for name in nodes if name in (out, ffn3, ffn3_next) or
                (name.startswith(("/feed_forward1/out_proj", "/feed_forward2/out_proj", "/feed_forward3/out_proj"))
                 and name.endswith("/MatMul_quant"))]
    selected = list(dict.fromkeys(selected))
    require(len(selected) == 37, f"frozen graph selected {len(selected)} nodes, expected 37")
    require(all(selected.count(name) == 1 for name in selected), "duplicate selected node names")
    rest = sorted(name for name in selected if name not in (out, ffn3, ffn3_next))
    legacy = [out, ffn3, ffn3_next, *rest]
    if not expanded:
        return legacy

    require(sha(inventory_path) == FROZEN_INVENTORY_SHA256,
            "expanded inventory SHA-256 differs from frozen P7-002 audit")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    require(inventory.get("deployable") is False and
            inventory.get("sources", {}).get("model", {}).get("sha256") == FROZEN_MODEL_SHA256,
            "expanded capacity inventory is not bound to the frozen model")
    graph_names = {node.name for node in model.graph.node}
    rows = {row["node"]: row for row in inventory.get("nodes", []) if row.get("node") in graph_names}
    require(len(rows) == len(inventory.get("nodes", [])), "inventory contains node names absent from source graph")
    # These regular expressions encode the frozen task scope. Candidate inclusion is
    # independently decided from shape/capacity fields in the reviewed CPU inventory.
    import re
    ffn_in = re.compile(r"^/feed_forward[123]/in_proj(?:_\d+)?/MatMul_quant$")
    top_in = re.compile(r"^/in_proj(?:_\d+)?/MatMul_quant$")
    top_out = re.compile(r"^/out_proj(?:_\d+)?/MatMul_quant$")
    added = []
    class_counts = {"ffn_in_proj": 0, "top_in_proj": 0, "top_out_proj": 0}
    for name, row in rows.items():
        family = ("ffn_in_proj" if ffn_in.fullmatch(name) else
                  "top_in_proj" if top_in.fullmatch(name) else
                  "top_out_proj" if top_out.fullmatch(name) else None)
        if family is None:
            continue
        require(row.get("boundary") == "u8_dynamic_za_s8_zb0_i32",
                f"{name}: inventory numeric boundary differs")
        m, k, n = (int(row[key]) for key in ("m", "k", "n"))
        work_count = ((m + TILE_M - 1) // TILE_M) * ((n + TILE_N - 1) // TILE_N)
        slices = (k + TILE_K - 1) // TILE_K
        input_packet = 8 + slices * TILE_M * TILE_K + slices * TILE_K * TILE_N
        tx_staging = work_count * round_up(input_packet, SLOT_ALIGN)
        output_staging = 4 * m * n
        fits = (work_count <= 96 and tx_staging <= 4 * 1024 * 1024 and
                input_packet <= (1 << 16) - 1 and output_staging <= (1 << 16) - 1)
        if fits:
            require(row.get("transport_8x8", {}).get("fits") is True,
                    f"{name}: independent capacity says fits but frozen audit rejects it")
            added.append(name)
            class_counts[family] += 1
    require(class_counts == {"ffn_in_proj": 12, "top_in_proj": 52, "top_out_proj": 60},
            f"expanded capacity family counts differ: {class_counts}")
    expected = legacy + sorted(added)
    require(len(expected) == 161 and len(set(expected)) == 161,
            f"expanded frozen selection must contain 161 unique nodes, got {len(expected)}")
    if linear_pos:
        linear_rows = {row["node"]: row for row in inventory.get("nodes", [])
                       if row.get("node", "").startswith("/linear_pos")}
        require(len(linear_rows) == 12, f"frozen inventory must identify 12 /linear_pos nodes, got {len(linear_rows)}")
        linear_nodes = []
        for name, row in linear_rows.items():
            require(name in graph_names and row.get("boundary") == "u8_dynamic_za_s8_zb0_i32",
                    f"{name}: missing source node or expected integer boundary")
            m, k, n = (int(row[key]) for key in ("m", "k", "n"))
            work_count = ((m + TILE_M - 1) // TILE_M) * ((n + TILE_N - 1) // TILE_N)
            slices = (k + TILE_K - 1) // TILE_K
            input_packet = 8 + slices * TILE_M * TILE_K + slices * TILE_K * TILE_N
            tx_staging = work_count * round_up(input_packet, SLOT_ALIGN)
            output_staging = 4 * m * n
            fits = (work_count <= 96 and tx_staging <= 4 * 1024 * 1024 and
                    input_packet <= (1 << 16) - 1 and output_staging <= (1 << 16) - 1)
            require(fits and row.get("transport_8x8", {}).get("fits") is True,
                    f"{name}: linear-pos candidate exceeds or disagrees with frozen 8x8 capacity")
            linear_nodes.append(name)
        expected += sorted(linear_nodes)
        require(len(expected) == 173 and len(set(expected)) == 173,
                f"linear-pos frozen selection must contain 173 unique nodes, got {len(expected)}")
    return expected


def flatten_a(a: np.ndarray) -> np.ndarray:
    require(a.ndim >= 2, f"A must have rank >=2, got {a.shape}")
    return a.reshape(-1, a.shape[-1])


def round_up(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


def oracle_packet(a: np.ndarray, b: np.ndarray, za: int, m0: int, n0: int) -> bytes:
    m, k = a.shape
    n = b.shape[1]
    mv, nv = min(TILE_M, m - m0), min(TILE_N, n - n0)
    data = bytearray([za] + [0] * (AXIS_BYTES - 1))
    for k0 in range(0, k, TILE_K):
        kv = min(TILE_K, k - k0)
        for r in range(TILE_M):
            for q in range(TILE_K):
                data.append(int(a[m0 + r, k0 + q]) if r < mv and q < kv else za)
        data.extend(bytes((-len(data)) % AXIS_BYTES))
        for q in range(TILE_K):
            for c in range(TILE_N):
                data.append(int(b[k0 + q, n0 + c]) & 0xff if q < kv and c < nv else 0)
        if k0 + kv < k:
            data.extend(bytes((-len(data)) % AXIS_BYTES))
    return bytes(data)


def validate_packet(packet: bytes, a: np.ndarray, b: np.ndarray, za: int,
                    m0: int, n0: int, work: dict, work_name: str) -> None:
    m, k = a.shape
    n = b.shape[1]
    mv, nv = min(TILE_M, m - m0), min(TILE_N, n - n0)
    count = (k + TILE_K - 1) // TILE_K
    require(len(packet) == 8 + count * 1024, f"{work_name}: packet length {len(packet)}")
    require(packet[0] == za and packet[1:8] == bytes(7), f"{work_name}: PARAM bytes")
    segments = work.get("segments")
    require(isinstance(segments, list) and len(segments) == 1 + 2 * count,
            f"{work_name}: segment count")
    p = segments[0]
    require(p.get("role") == "PARAM" and p.get("byte_offset") == 0 and
            p.get("payload_bytes") == 1 and p.get("storage_bytes") == 8,
            f"{work_name}: PARAM segment geometry")
    for sid, k0 in enumerate(range(0, k, TILE_K)):
        kv = min(TILE_K, k - k0)
        aseg, bseg = segments[1 + 2 * sid:3 + 2 * sid]
        abase = 8 + sid * 1024
        bbase = abase + 512
        require((aseg.get("role"), aseg.get("slice_id"), aseg.get("k0"), aseg.get("byte_offset")) ==
                ("A", sid, k0, abase), f"{work_name}: A segment {sid} metadata")
        require((bseg.get("role"), bseg.get("slice_id"), bseg.get("k0"), bseg.get("byte_offset")) ==
                ("B", sid, k0, bbase), f"{work_name}: B segment {sid} metadata")
        aa = np.frombuffer(packet[abase:abase + 512], dtype=np.uint8).reshape(TILE_M, TILE_K)
        bb = np.frombuffer(packet[bbase:bbase + 512], dtype=np.int8).reshape(TILE_K, TILE_N)
        expected_a = np.full((TILE_M, TILE_K), za, dtype=np.uint8)
        expected_a[:mv, :kv] = a[m0:m0 + mv, k0:k0 + kv]
        expected_b = np.zeros((TILE_K, TILE_N), dtype=np.int8)
        expected_b[:kv, :nv] = b[k0:k0 + kv, n0:n0 + nv]
        require(np.array_equal(aa, expected_a), f"{work_name}: A valid bytes/padding slice {sid}")
        require(np.array_equal(bb, expected_b), f"{work_name}: B valid bytes/padding slice {sid}")


def load_blocks(candidate: Path, model_path: Path, capture_path: Path,
                expanded: bool = False, inventory_path: Path = INVENTORY_PATH,
                linear_pos: bool = False) -> tuple[list[dict], dict]:
    require(sha(model_path) == FROZEN_MODEL_SHA256, "source ONNX SHA-256 differs from frozen model")
    model = onnx.load(model_path, load_external_data=False)
    canonical = expected_node_order(model, expanded, inventory_path, linear_pos)
    manifest = json.loads((candidate / "manifest.json").read_text(encoding="utf-8"))
    require(manifest.get("deployable") is False, "batch candidate must remain deployable=false")
    require(manifest.get("source_model", {}).get("sha256") == FROZEN_MODEL_SHA256,
            "manifest source model hash differs from frozen ONNX")
    require(manifest.get("source_model", {}).get("path") == DEFAULT_MODEL.relative_to(ROOT).as_posix(),
            "manifest source model path differs from the frozen source")
    require(manifest.get("inventory", {}).get("sha256") == FROZEN_INVENTORY_SHA256,
            "manifest inventory hash differs from the frozen CPU audit")
    graph_path = candidate / "model.ffn_batch_test_hal.onnx"
    require(manifest.get("graph", {}).get("sha256") == sha(graph_path),
            "candidate graph hash differs from manifest")
    require(manifest.get("capture", {}).get("sha256") == sha(capture_path),
            "candidate capture hash differs from manifest")
    if manifest.get("capture", {}).get("sha256"):
        require(manifest["capture"]["sha256"] == sha(capture_path), "capture hash mismatch")
    records = manifest.get("blocks")
    count = 173 if linear_pos else (161 if expanded else 37)
    require(isinstance(records, list) and len(records) == count,
            f"manifest must contain {count} block records")
    by_id = {int(row["projection_id"]): row for row in records}
    require(set(by_id) == set(range(1, count + 1)), f"projection_id set must be exactly 1..{count}")
    require([by_id[i]["node"] for i in range(1, count + 1)] == canonical,
            "projection_id -> source node mapping differs from frozen ID rule")
    initializers = {x.name: numpy_helper.to_array(x) for x in model.graph.initializer}
    nodes = {node.name: node for node in model.graph.node}
    candidate_model = onnx.load(graph_path, load_external_data=False)
    candidate_nodes = {node.name: node for node in candidate_model.graph.node}
    require(len(candidate_nodes) == len(candidate_model.graph.node), "candidate ONNX contains duplicate named nodes")
    require(set(nodes) == set(candidate_nodes), "candidate ONNX node set differs from frozen source graph")
    expected_ids = {name: index for index, name in enumerate(canonical, start=1)}
    for name, source_node in nodes.items():
        rewritten = candidate_nodes[name]
        if name in expected_ids:
            attrs = {attr.name: onnx.helper.get_attribute_value(attr) for attr in rewritten.attribute}
            require(rewritten.domain == "asr.test.hal" and rewritten.op_type == "FixedMatMulIntegerBatch" and
                    attrs == {"projection_id": expected_ids[name]}, f"candidate rewrite identity differs: {name}")
            require(list(rewritten.input) == list(source_node.input) and
                    list(rewritten.output) == list(source_node.output),
                    f"candidate rewrite changed source edges: {name}")
        else:
            require(rewritten.SerializeToString() == source_node.SerializeToString(),
                    f"candidate changed non-selected source node: {name}")
    producer_by_output = {output: node for node in model.graph.node for output in node.output}
    capture = np.load(capture_path, allow_pickle=False)
    result = []
    for projection_id in range(1, count + 1):
        meta = by_id[projection_id]
        node_name = canonical[projection_id - 1]
        require(meta.get("name") == f"p{projection_id}", f"block {projection_id}: name")
        require(meta.get("node") == node_name, f"block {projection_id}: node identity")
        node = nodes[node_name]
        require(node.op_type == "MatMulInteger" and len(node.input) == 4,
                f"block {projection_id}: source op contract")
        quantizer = producer_by_output.get(node.input[0])
        require(quantizer is not None and quantizer.op_type == "DynamicQuantizeLinear" and
                len(quantizer.output) >= 3 and quantizer.output[0] == node.input[0] and
                quantizer.output[2] == node.input[2],
                f"block {projection_id}: source dynamic A/Za binding differs")
        weight_name = node.input[1]
        require(meta.get("weight_name") == weight_name, f"block {projection_id}: initializer name")
        b = initializers[weight_name]
        require(b.dtype == np.int8 and b.ndim == 2, f"block {projection_id}: B dtype/rank")
        weight_hash = hashlib.sha256(np.ascontiguousarray(b).tobytes()).hexdigest()
        require(meta.get("weight_sha256") == weight_hash, f"block {projection_id}: B hash")
        require(bool(node.input[2]) and bool(node.input[0]),
                f"block {projection_id}: A/Za graph edges must be named")
        require(node.input[3] in initializers and initializers[node.input[3]].dtype == np.int8 and
                initializers[node.input[3]].shape == () and int(initializers[node.input[3]]) == 0,
                f"block {projection_id}: source Zb must be scalar S8 zero")
        key = f"p{projection_id}"
        require(all(f"{key}_{suffix}" in capture for suffix in ("a", "za", "y")),
                f"capture missing {key}_a/za/y")
        a_raw, za_arr, y_raw = capture[f"{key}_a"], capture[f"{key}_za"], capture[f"{key}_y"]
        require(list(a_raw.shape) == meta.get("a_shape"), f"{key}: A shape vs manifest")
        require(list(b.shape) == meta.get("b_shape"), f"{key}: B shape vs manifest")
        require(list(y_raw.shape) == meta.get("y_shape"), f"{key}: Y shape vs manifest")
        require(a_raw.dtype == np.uint8 and za_arr.dtype == np.uint8 and za_arr.shape == (),
                f"{key}: A/Za dtype or scalar rank")
        require(y_raw.dtype == np.int32, f"{key}: Y must be int32")
        a = flatten_a(a_raw)
        m, k = a.shape
        require(b.shape[0] == k and y_raw.shape[-1] == b.shape[1] and
                int(np.prod(y_raw.shape[:-1])) == m, f"{key}: flattened GEMM dimensions")
        if meta.get("gemm") is not None:
            require((m, k, b.shape[1]) == tuple(meta["gemm"].get(axis) for axis in ("m", "k", "n")),
                    f"{key}: manifest GEMM dimensions")
        za = int(za_arr)
        y64 = (a.astype(np.int64) - za) @ b.astype(np.int64)
        require(y64.min() >= -(1 << 31) and y64.max() < (1 << 31), f"{key}: INT32 overflow")
        require(np.array_equal(y64.reshape(y_raw.shape), y_raw.astype(np.int64)),
                f"{key}: source capture Y differs from independent INT64 oracle")
        schedule_path = candidate / key / "schedule.json"
        packet_path = candidate / key / "input_packets.bin"
        golden_path = candidate / key / "output_packets.bin"
        schedule = json.loads(schedule_path.read_text(encoding="utf-8"))
        packets, gold = packet_path.read_bytes(), golden_path.read_bytes()
        require(schedule.get("gemm") == {"m": m, "k": k, "n": int(b.shape[1])}, f"{key}: schedule GEMM")
        require(schedule.get("tile") == {"m": TILE_M, "k": TILE_K, "n": TILE_N} and
                schedule.get("axis_bytes") == AXIS_BYTES, f"{key}: tile/AXIS contract")
        coords = [(m0, n0) for m0 in range(0, m, TILE_M) for n0 in range(0, b.shape[1], TILE_N)]
        works = schedule.get("works", [])
        require(len(works) == len(coords), f"{key}: work count")
        slices = (k + TILE_K - 1) // TILE_K
        packet_bytes = 8 + slices * TILE_M * TILE_K + slices * TILE_K * TILE_N
        independent_tx_staging = len(coords) * round_up(packet_bytes, SLOT_ALIGN)
        independent_rx_staging = 4 * m * int(b.shape[1])
        if expanded:
            require(len(coords) <= 96 and independent_tx_staging <= 4 * 1024 * 1024,
                    f"{key}: independent 8x8 work/TX staging capacity exceeded")
            require(packet_bytes <= 0xffff and independent_rx_staging <= 0xffff,
                    f"{key}: independent 16-bit BTT capacity exceeded")
        tx_cursor = out_cursor = 0
        for work_id, ((m0, n0), work) in enumerate(zip(coords, works)):
            mv, nv = min(TILE_M, m - m0), min(TILE_N, b.shape[1] - n0)
            require((work.get("work_id"), work.get("batch_instance"), work.get("m0"), work.get("n0"),
                     work.get("m_valid"), work.get("n_valid")) == (work_id, 0, m0, n0, mv, nv),
                    f"{key}: work {work_id} coordinate/order")
            inp = int(work["input_bytes"])
            out = int(work["output_bytes"])
            require(work.get("slice_count") == (k + TILE_K - 1) // TILE_K, f"{key}: work {work_id} slice count")
            require(work.get("tx_slot_offset") == tx_cursor and
                    work.get("tx_slot_bytes") == round_up(inp, SLOT_ALIGN), f"{key}: work {work_id} TX reference")
            require(out == 4 * mv * nv, f"{key}: work {work_id} output length")
            packet = packets[tx_cursor:tx_cursor + inp]
            require(len(packet) == inp, f"{key}: work {work_id} packet reference truncated")
            slot_bytes = int(work["tx_slot_bytes"])
            require(packets[tx_cursor + inp:tx_cursor + slot_bytes] == bytes(slot_bytes - inp),
                    f"{key}: work {work_id} TX slot alignment padding must be zero")
            validate_packet(packet, a, b, za, m0, n0, work, f"{key}/work{work_id}")
            require(packet == oracle_packet(a, b, za, m0, n0), f"{key}: work {work_id} independent packet bytes")
            expected = y64[m0:m0 + mv, n0:n0 + nv].astype("<i4").tobytes(order="C")
            actual = gold[out_cursor:out_cursor + out]
            require(actual == expected, f"{key}: work {work_id} output packet vs INT64 oracle")
            tx_cursor += int(work["tx_slot_bytes"])
            out_cursor += out
        require(tx_cursor == len(packets), f"{key}: unreferenced TX packet tail")
        require(out_cursor == len(gold), f"{key}: unreferenced output packet tail")
        result.append({"projection_id": projection_id, "name": key, "node": node_name,
                       "gemm": {"m": m, "k": k, "n": int(b.shape[1])},
                       "work_count": len(works),
                       "input_payload_bytes": sum(int(w["input_bytes"]) for w in works),
                       "input_storage_bytes": len(packets), "output_bytes": len(gold),
                       "schedule_sha256": sha(schedule_path), "input_packets_sha256": sha(packet_path),
                       "output_packets_sha256": sha(golden_path), "work_records": works,
                       "schedule": schedule, "packet_path": packet_path, "golden_path": golden_path,
                       "input_path": packet_path})
    if linear_pos:
        require(manifest.get("scope") == "opt_in_linear_pos_gemm_candidate", "linear-pos candidate scope mismatch")
    elif expanded:
        require(manifest.get("scope") == "opt_in_expanded_gemm_candidate", "expanded candidate scope mismatch")
    else:
        require(manifest.get("scope") == "opt_in_ffn_batch_candidate", "37-node candidate scope mismatch")
    return result, manifest


def validate_control_profile(candidate: Path, blocks: list[dict]) -> dict:
    profile = json.loads((candidate / "control_profile.json").read_text(encoding="utf-8"))
    actual = profile.get("works")
    require(isinstance(actual, list), "control_profile.works missing")
    expected = []
    for b in blocks:
        for w in b["work_records"]:
            expected.append({"block_id": b["projection_id"], "shape_id": 1, "work_id": w["work_id"],
                             "expect_in_bytes": w["input_bytes"], "expect_out_bytes": w["output_bytes"],
                             "m0": w["m0"], "n0": w["n0"], "m_valid": w["m_valid"],
                             "n_valid": w["n_valid"], "k_total": b["gemm"]["k"]})
    fields = ("block_id", "shape_id", "work_id", "expect_in_bytes", "expect_out_bytes",
              "m0", "n0", "m_valid", "n_valid", "k_total")
    rows = [{k: row.get(k) for k in fields}
            for row in actual]
    require(rows == expected, f"control_profile work rows/order/lengths differ from all {len(blocks)} independent schedules")
    require(len(rows) == len(expected), "control_profile has missing or extra work rows")
    if len(blocks) == 173:
        require(profile.get("deployable") is False, "linear-pos M6 profile must remain deployable=false")
        constants = profile.get("constants", {})
        require(constants.get("BUILD_ID") == 0xF600000A and constants.get("CONFIG_ID") == 0xF600030A,
                "linear-pos BUILD_ID/CONFIG_ID mismatch")
        require(len(rows) == 8696, f"linear-pos M6 work count must be 8696, got {len(rows)}")
    elif len(blocks) == 161:
        require(profile.get("deployable") is False, "expanded M6 profile must remain deployable=false")
        constants = profile.get("constants", {})
        require(constants.get("BUILD_ID") == 0xF6000009 and constants.get("CONFIG_ID") == 0xF6000309,
                "expanded BUILD_ID/CONFIG_ID mismatch")
        require(len(rows) == 8256, f"expanded M6 work count must be 8256, got {len(rows)}")
    else:
        require(len(blocks) == 37, "candidate must contain either 37 or 161 blocks")
    return profile


def choose_rtl_representatives(blocks: list[dict]) -> list[tuple[int, int]]:
    chosen: list[tuple[int, int]] = []
    shape_first: dict[tuple[int, int, int], int] = {}
    for b in blocks:
        shape = (b["gemm"]["m"], b["gemm"]["k"], b["gemm"]["n"])
        if shape not in shape_first:
            shape_first[shape] = b["projection_id"]
            chosen.append((b["projection_id"], 0))
    # Exercise shape identity with at least two distinct IDs sharing one shape.
    by_shape: dict[tuple[int, int, int], list[int]] = {}
    for b in blocks:
        by_shape.setdefault(tuple(b["gemm"][k] for k in ("m", "k", "n")), []).append(b["projection_id"])
    shared = next((ids for ids in by_shape.values() if len(ids) >= 2), None)
    require(shared is not None, "no same-shape distinct IDs available for RTL identity check")
    chosen.append((shared[1], 0))
    # Explicitly force a short M row if the graph has a four-row projection.
    short = next((b for b in blocks if b["gemm"]["m"] == 4), None)
    if short:
        chosen.append((short["projection_id"], 0))
    if len(blocks) == 173:
        wanted = {(319, 48, 16), (159, 48, 16), (79, 48, 16), (39, 48, 32)}
        found = set()
        for b in blocks[161:]:
            shape = tuple(b["gemm"][k] for k in ("m", "k", "n"))
            if shape in wanted and shape not in found:
                works = b["work_records"]
                last_m0 = ((shape[0] - 1) // TILE_M) * TILE_M
                work_id = next((i for i, w in enumerate(works)
                                if w["m0"] == last_m0 and w["n0"] == 0), None)
                require(work_id is not None, f"linear-pos {shape}: final M-tile work missing")
                chosen.append((b["projection_id"], work_id))
                found.add(shape)
        require(found == wanted, f"linear-pos RTL geometries missing: {wanted - found}")
        for b in blocks[161:]:
            shape = tuple(b["gemm"][k] for k in ("m", "k", "n"))
            if shape in wanted and (b["projection_id"], 0) not in chosen:
                chosen.append((b["projection_id"], 0))
        by_shape_new: dict[tuple[int, int, int], list[int]] = {}
        for b in blocks[161:]:
            by_shape_new.setdefault(tuple(b["gemm"][k] for k in ("m", "k", "n")), []).append(b["projection_id"])
        same_shape = next((ids for ids in by_shape_new.values() if len(ids) > 1), None)
        require(same_shape is not None, "linear-pos candidate lacks same-shape distinct IDs")
        chosen.append((same_shape[1], 0))
        chosen.append((1, 0))
        chosen.append((161, 0))
    # Deduplicate while preserving order.
    return list(dict.fromkeys(chosen))


def build_fixture(blocks: list[dict], profile: dict, out: Path) -> list[dict]:
    selected = choose_rtl_representatives(blocks)
    packet_blob, golden_blob, cases = bytearray(), bytearray(), []
    for projection_id, work_id in selected:
        block = blocks[projection_id - 1]
        work = block["work_records"][work_id]
        packet_file = block["input_path"]
        golden_file = block["golden_path"]
        full_packet = packet_file.read_bytes()
        schedule = block["schedule"]
        packet = full_packet[work["tx_slot_offset"]:work["tx_slot_offset"] + work["input_bytes"]]
        out_start = sum(int(x["output_bytes"]) for x in schedule["works"][:work_id])
        golden = golden_file.read_bytes()[out_start:out_start + work["output_bytes"]]
        po, go = len(packet_blob), len(golden_blob)
        packet_blob.extend(packet); golden_blob.extend(golden)
        cases.append({"projection_id": projection_id, "work_id": work_id,
                      "tag": 900 + len(cases), "packet_offset": po, "input_bytes": len(packet),
                      "gold_offset": go, "output_bytes": len(golden),
                      "gemm": block["gemm"]})
    (out / "packet.hex").write_text("".join(f"{v:02x}\n" for v in packet_blob), encoding="ascii")
    (out / "gold.hex").write_text("".join(f"{v:02x}\n" for v in golden_blob), encoding="ascii")
    (out / "cases.txt").write_text("".join(
        f"{c['projection_id']} {c['work_id']} {c['tag']} {c['packet_offset']} {c['input_bytes']} "
        f"{c['gold_offset']} {c['output_bytes']}\n" for c in cases), encoding="ascii")
    return cases


def run_rtl(candidate: Path, out: Path, blocks: list[dict], profile: dict) -> tuple[list[dict], list[dict]]:
    gen_dir = out / "generated"
    generated_profile = out / "control_profile.json"
    generated_profile.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    cmd = [sys.executable, str(ROOT / "scripts/model_preparation/generate_m6_control_profile.py"),
           "--profile", str(generated_profile), "--output-dir", str(gen_dir)]
    proc = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (out / "profile_generation.log").write_text(proc.stdout, encoding="utf-8")
    require(proc.returncode == 0, "M6 profile generation failed: " + proc.stdout[-2000:])
    sources = [ROOT / "model/prepared/20261123-navigator-8x8-reference/reference_constants.sv",
               gen_dir / "m6_control_params_pkg.sv", ROOT / "pl/tb/integration/tb_ffn_batch.sv"] + [ROOT / x for x in RTL_FILES]
    iv, vvp = shutil.which("iverilog"), shutil.which("vvp")
    require(iv and vvp, "iverilog and vvp are required for RTL replay")
    compile_cmd = [iv, "-g2012", "-s", "tb_ffn_batch", "-o", str(out / "simulation.vvp"), *map(str, sources)]
    comp = subprocess.run(compile_cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (out / "compile.log").write_text(comp.stdout, encoding="utf-8")
    require(comp.returncode == 0, "RTL compile failed")
    sim_cmd = [vvp, str(out / "simulation.vvp"), "+packet=" + str(out / "packet.hex"),
               "+gold=" + str(out / "gold.hex"), "+cases=" + str(out / "cases.txt"),
               f"+max_block={len(blocks)}"]
    sim = subprocess.run(sim_cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (out / "simulation.log").write_text(sim.stdout, encoding="utf-8")
    require(sim.returncode == 0 and "PASS FFN batch M6/M7/M8" in sim.stdout, "RTL simulation failed")
    return [{"argv": cmd, "exit_code": proc.returncode, "output": proc.stdout},
            {"argv": compile_cmd, "exit_code": comp.returncode, "output": comp.stdout},
            {"argv": sim_cmd, "exit_code": sim.returncode, "output": sim.stdout}], sources


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--candidate-dir", type=Path, default=DEFAULT_CANDIDATE)
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--capture", type=Path)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--expanded", action="store_true",
                    help="validate the frozen 161-node candidate; without this, validate the 37-node bundle")
    ap.add_argument("--linear-pos", action="store_true",
                    help="validate the frozen 173-node /linear_pos extension (implies --expanded)")
    ap.add_argument("--inventory", type=Path, default=INVENTORY_PATH,
                    help="frozen CPU inventory used by independent expanded capacity derivation")
    args = ap.parse_args()
    candidate = args.candidate_dir.resolve()
    capture = (args.capture or candidate / "capture.npz").resolve()
    out = args.output_dir.resolve()
    require(not out.exists(), "output directory must be new")
    out.mkdir(parents=True)
    run_commands, source_paths, cases = [], [], []
    try:
        expanded = args.expanded or args.linear_pos
        blocks, manifest = load_blocks(candidate, args.model.resolve(), capture, expanded,
                                       args.inventory.resolve(), args.linear_pos)
        profile = validate_control_profile(candidate, blocks)
        block_count = 173 if args.linear_pos else (161 if expanded else 37)
        require(len(blocks) == block_count, f"candidate block count {len(blocks)} != {block_count}")
        distinct_shapes = {tuple(b["gemm"][k] for k in ("m", "k", "n")) for b in blocks}
        if args.linear_pos:
            require(len(distinct_shapes) == 42, f"linear-pos candidate must contain 42 distinct shapes, got {len(distinct_shapes)}")
            require(sum(b["work_count"] for b in blocks) == 8696, "linear-pos work total must be 8696")
            require(sum(b["output_bytes"] for b in blocks) == 510496 * 4,
                    "linear-pos output coverage must be 510496 INT32 elements")
            require(sum(b["input_payload_bytes"] for b in blocks) == 46_100_416,
                    "linear-pos TX payload total must be 46,100,416 bytes")
            require({tuple(b["gemm"][k] for k in ("m", "k", "n")) for b in blocks[161:]} ==
                    {(319, 48, 16), (159, 48, 16), (79, 48, 16), (39, 48, 32)},
                    "linear-pos nodes must use the four frozen geometries")
        elif args.expanded:
            require(len(distinct_shapes) == 38, f"expanded candidate must contain 38 distinct shapes, got {len(distinct_shapes)}")
            require(sum(b["work_count"] for b in blocks) == 8256, "expanded work total must be 8256")
            require(sum(b["output_bytes"] for b in blocks) == 482560 * 4,
                    "expanded output coverage must be 482560 INT32 elements")
            require(sum(b["input_payload_bytes"] for b in blocks) == 45_646_336,
                    "expanded TX payload total must be 45,646,336 bytes")
            require(any(b["gemm"]["k"] == 48 for b in blocks) and
                    any(b["gemm"]["k"] == 144 for b in blocks), "expanded K=48/144 tail cases missing")
        cases = build_fixture(blocks, profile, out)
        run_commands, source_paths = run_rtl(candidate, out, blocks, profile)
        graph_path = candidate / "model.ffn_batch_test_hal.onnx"
        files = [Path(__file__), args.model.resolve(), capture, args.inventory.resolve(), candidate / "manifest.json",
                 graph_path,
                 candidate / "control_profile.json", *[ROOT / x for x in SPEC_FILES],
                 *[candidate / f"p{i}" / n for i in range(1, block_count + 1)
                   for n in ("schedule.json", "input_packets.bin", "output_packets.bin")], *source_paths]
        snapshot = {str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p): sha(p) for p in files}
        result = {"status": "PASS", "task_id": "P7-002" if args.linear_pos else "P7-003",
                  "test_ids": ["T-DATA-01", "T-COMPUTE-01", "T-INTEG-01"],
                  "invocation": [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]],
                  "verification_mode": "linear_pos_173" if args.linear_pos else ("expanded_161" if expanded else "default_37"),
                  "acceptance_status": {"independent_int64_and_packet_oracle": "PASS",
                      "m6_m7_m8_icarus_replay": "PASS", "host_ort_full_graph": "NOT_RUN_BY_THIS_TASK",
                      "board_dma": "NOT_RUN", "end_to_end_performance": "NOT_RUN"},
                  "spec_versions": {name: sha(ROOT / name) for name in SPEC_FILES},
                  "verified_code_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                      text=True, stdout=subprocess.PIPE, check=True).stdout.strip(),
                  "working_tree_snapshot": snapshot,
                  "source_model_sha256": sha(args.model.resolve()), "capture_sha256": sha(capture),
                  "capacity_inventory_sha256": sha(args.inventory.resolve()),
                  "bundle_manifest_sha256": sha(candidate / "manifest.json"), "manifest_scope": manifest.get("scope"),
                  "distinct_shape_count": len(distinct_shapes),
                  "blocks": [{k: b[k] for k in ("projection_id", "name", "node", "gemm", "work_count",
                                                       "input_payload_bytes", "input_storage_bytes", "output_bytes",
                                                       "schedule_sha256", "input_packets_sha256", "output_packets_sha256")} for b in blocks],
                  "block_count": len(blocks), "work_count": sum(b["work_count"] for b in blocks),
                  "input_payload_bytes": sum(b["input_payload_bytes"] for b in blocks),
                  "input_storage_bytes": sum(b["input_storage_bytes"] for b in blocks),
                  "output_bytes": sum(b["output_bytes"] for b in blocks),
                  "rtl_representatives": cases, "simulator": "Icarus Verilog", "commands": run_commands,
                  "tool_versions": {"python": sys.version,
                      "iverilog": subprocess.run([shutil.which("iverilog"), "-V"], text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False).stdout.splitlines()[0],
                      "vvp": subprocess.run([shutil.which("vvp"), "-V"], text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False).stdout.splitlines()[0]},
                  "platform": platform.platform(), "python": sys.version,
                  "limitations": ["deployable=false candidate", "no Vivado synthesis, board DMA, or end-to-end performance claim"]}
        (out / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        report = [f"# {'P7-002 linear-pos' if args.linear_pos else 'P7-003 FFN batch'} verification", "", "Task status: DONE (offline host reference + Icarus RTL scope)",
                  "", f"Verified code commit: `{result['verified_code_commit']}`",
                  f"Source model SHA-256: `{result['source_model_sha256']}`",
                  f"Capacity inventory SHA-256: `{result['capacity_inventory_sha256']}`",
                  f"Candidate manifest SHA-256: `{result['bundle_manifest_sha256']}`",
                  f"Independent INT64 / packet / M6 work-table check: **PASS** ({result['block_count']} nodes, "
                  f"{result['work_count']} work records, {result['input_payload_bytes']:,} TX payload bytes, "
                  f"{result['input_storage_bytes']:,} TX staging bytes)",
                  f"M6/M7/M8 Icarus representatives: **PASS** ({len(cases)} valid cases; each of the "
                  f"{len(distinct_shapes)} distinct M/K/N shapes, same-shape distinct IDs, M=4 if present, "
                  "and invalid ID)",
                  "Host full graph ORT comparison: NOT_RUN by this verification task; separately owned by main Agent.",
                  "Board DMA, Vivado synthesis and end-to-end performance: NOT_RUN.",
                  "Icarus `$readmemh` short-file warnings are recorded verbatim in `simulation.log`; the fixture arrays "
                  "are fixed-size and all addressed bytes are independently range-checked before simulation. Any zero-fill "
                  "warning is benign only because the initialized prefix is the complete referenced fixture range.", "",
                  "Full evidence is in `result.json`, `compile.log`, `simulation.log`, `profile_generation.log`, "
                  "`packet.hex`, `gold.hex` and `cases.txt`. Exact tool commands, exit codes, stdout and source/spec hashes "
                  "are recorded in `result.json`.", ""]
        (out / "report.md").write_text("\n".join(report), encoding="utf-8")
        print(json.dumps({"status": "PASS", "report": str(out / "result.json"),
                          "nodes": len(blocks), "works": result["work_count"], "rtl_cases": len(cases)}))
    except Exception as exc:
        failure = {"status": "FAIL", "error": str(exc), "task_id": "P7-002" if args.linear_pos else "P7-003",
                   "verified_code_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                       text=True, stdout=subprocess.PIPE).stdout.strip(),
                   "spec_versions": {name: sha(ROOT / name) for name in SPEC_FILES if (ROOT / name).is_file()},
                   "commands": run_commands}
        (out / "failure.json").write_text(json.dumps(failure, indent=2) + "\n", encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
