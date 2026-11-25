#!/usr/bin/env python3
"""Independent P1-006 packet and arithmetic oracle; no packer imports for expected data."""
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
MODEL = (
    ROOT
    / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx"
)
CAPTURE = ROOT / "reports/P1-005/20261123-dual-projection/raw/capture_final.npz"
PROFILE_PATH = ROOT / "configs/model_preparation/navigator_dma_8x8_reference.json"
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
TILE = PROFILE["tile"]
AXIS_BYTES = PROFILE["transport"]["axis_bytes"]
SLOT_ALIGNMENT = PROFILE["transport"]["packet_slot_alignment_bytes"]
PARAM_BYTES = PROFILE["param"]["payload_bytes"]
M_TILE, K_TILE, N_TILE = TILE["rows"], TILE["k"], TILE["cols"]


def round_up(size, alignment):
    return ((size + alignment - 1) // alignment) * alignment


def tile_origins(m, n):
    return [(row, col) for row in range(0, m, M_TILE) for col in range(0, n, N_TILE)]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def oracle_packet(a, b, za, m0, n0):
    """Return physical packet and logical coordinates using spec formulas directly."""
    m, k = a.shape
    _, n = b.shape
    mv, nv = min(M_TILE, m - m0), min(N_TILE, n - n0)
    data = bytearray([za] + [0] * (AXIS_BYTES - 1))
    for k0 in range(0, k, K_TILE):
        kv = min(K_TILE, k - k0)
        for r in range(M_TILE):
            for q in range(K_TILE):
                data.append(int(a[m0 + r, k0 + q]) if r < mv and q < kv else za)
        data.extend(bytes((-len(data)) % AXIS_BYTES))
        for q in range(K_TILE):
            for c in range(N_TILE):
                data.append(int(b[k0 + q, n0 + c]) & 255 if q < kv and c < nv else 0)
        if k0 + kv < k:
            data.extend(bytes((-len(data)) % AXIS_BYTES))
    return bytes(data)


def oracle_output(a, b, za):
    out = (a.astype(np.int64) - za) @ b.astype(np.int64)
    if out.min() < -(1 << 31) or out.max() >= (1 << 31):
        raise ValueError("int32 overflow")
    return out.astype("<i4")


def operands():
    model = onnx.load(MODEL)
    nodes = {n.name: n for n in model.graph.node}
    init = {i.name: numpy_helper.to_array(i) for i in model.graph.initializer}
    cap = np.load(CAPTURE, allow_pickle=False)
    result = []
    reference = json.loads(
        (ROOT / "configs/model_preparation/fixed_projection_reference.json").read_text(
            encoding="utf-8"
        )
    )
    for prefix, block in zip(("out", "ffn"), reference["blocks"], strict=True):
        node = block["node"]
        shape = tuple(block["a_shape"])
        a, z, y = (cap[prefix + "_" + x] for x in ("a", "za", "y"))
        b = init[nodes[node].input[1]]
        assert a.shape == shape and a.dtype == np.uint8
        assert z.shape == () and z.dtype == np.uint8 and b.dtype == np.int8
        assert b.shape == tuple(block["b_shape"])
        assert y.dtype == np.int32 and y.shape == tuple(block["y_shape"])
        aa = a.reshape(-1, shape[-1])
        expected = oracle_output(aa, b, int(z))
        np.testing.assert_array_equal(expected.reshape(y.shape), y)
        result.append((prefix, aa, b, int(z), expected))
    return result


def synthetic_oracle():
    rng = np.random.default_rng(6006)
    a = rng.integers(0, 256, (9, 65), dtype=np.uint8)
    b = rng.integers(-128, 128, (65, 10), dtype=np.int8)
    z = 193
    y = oracle_output(a, b, z)
    return a, b, z, y


def check_schedule(schedule, a, b, za, expected, tx=None, outbytes=None):
    m, k = a.shape
    n = b.shape[1]
    assert schedule["gemm"] == {"m": m, "k": k, "n": n}
    assert schedule["tile"] == {"m": M_TILE, "k": K_TILE, "n": N_TILE}
    coords = tile_origins(m, n)
    assert len(schedule["works"]) == len(coords)
    offset = 0
    outpos = 0
    reconstructed = np.zeros((m, n), dtype="<i4")
    for wid, ((m0, n0), w) in enumerate(zip(coords, schedule["works"])):
        mv, nv = min(M_TILE, m - m0), min(N_TILE, n - n0)
        assert (w["work_id"], w["m0"], w["n0"], w["m_valid"], w["n_valid"]) == (
            wid,
            m0,
            n0,
            mv,
            nv,
        )
        ns = (k + K_TILE - 1) // K_TILE
        packet = oracle_packet(a, b, za, m0, n0)
        assert w["slice_count"] == ns and len(w["segments"]) == 1 + 2 * ns
        assert w["input_bytes"] == len(packet) and w["output_bytes"] == 4 * mv * nv
        assert w["tx_slot_offset"] == offset and w["tx_slot_bytes"] == round_up(
            len(packet), SLOT_ALIGNMENT
        )
        for size, key in (
            (len(packet), "input_last_tkeep"),
            (w["output_bytes"], "output_last_tkeep"),
        ):
            valid_last = (size - 1) % AXIS_BYTES + 1
            assert w[key] == (1 << valid_last) - 1
        p = w["segments"][0]
        fields = (
            "role",
            "slice_id",
            "byte_offset",
            "payload_bytes",
            "storage_bytes",
            "element_dtype",
            "physical_dims",
            "valid_dims",
        )
        segment_offset = round_up(PARAM_BYTES, AXIS_BYTES)
        assert tuple(p[key] for key in fields) == (
            "PARAM",
            None,
            0,
            PARAM_BYTES,
            segment_offset,
            "uint8",
            [1],
            [1],
        )
        assert p["fields"] == [
            dict(
                name="za",
                dtype="uint8",
                count=1,
                byte_offset=0,
                source="runtime",
                minimum=0,
                maximum=255,
            )
        ]
        for s in range(ns):
            k0 = s * K_TILE
            kv = min(K_TILE, k - k0)
            expected_segments = (
                ("A", [M_TILE, K_TILE], [mv, kv], "za", "uint8"),
                ("B", [K_TILE, N_TILE], [kv, nv], "zero", "int8"),
            )
            for j, (role, phys, valid, pad, dtype) in enumerate(expected_segments):
                x = w["segments"][1 + 2 * s + j]
                payload = phys[0] * phys[1]
                span = (
                    payload
                    if role == "B" and s == ns - 1
                    else round_up(payload, AXIS_BYTES)
                )
                assert tuple(x[key] for key in fields) == (
                    role,
                    s,
                    segment_offset,
                    payload,
                    span,
                    dtype,
                    phys,
                    valid,
                )
                assert (x["pad_rule"], x["k0"], x["first_k"], x["last_k"]) == (
                    pad,
                    k0,
                    s == 0,
                    s == ns - 1,
                )
                segment_offset += span
        assert segment_offset == len(packet)
        plan = [
            dict(src=r * nv * 4, dst=((m0 + r) * n + n0) * 4, length=nv * 4)
            for r in range(mv)
        ]
        assert w["copy_plan"] == plan
        if tx is not None:
            assert (
                tx[offset : offset + len(packet)] == packet
            ), f"packet mismatch work {wid}"
            assert not any(tx[offset + len(packet) : offset + w["tx_slot_bytes"]])
        tile = expected[m0 : m0 + mv, n0 : n0 + nv].astype("<i4").tobytes()
        if outbytes is not None:
            assert (
                outbytes[outpos : outpos + len(tile)] == tile
            ), f"output mismatch work {wid}"
            for cp in plan:
                src = outbytes[outpos + cp["src"] : outpos + cp["src"] + cp["length"]]
                raw = reconstructed.view(np.uint8).reshape(-1)
                raw[cp["dst"] : cp["dst"] + cp["length"]] = np.frombuffer(
                    src, dtype=np.uint8
                )
        outpos += len(tile)
        offset += w["tx_slot_bytes"]
    if tx is not None:
        assert len(tx) == offset
    if outbytes is not None:
        assert len(outbytes) == outpos
        np.testing.assert_array_equal(reconstructed, expected)
    st = schedule["staging"]
    rx = round_up(max(w["output_bytes"] for w in schedule["works"]), SLOT_ALIGNMENT)
    logical = round_up(m * n * 4, SLOT_ALIGNMENT)
    caps = PROFILE["capacities"]
    assert (
        st["tx_bytes"] == offset
        and st["rx_bytes"] == rx
        and st["logical_output_bytes"] == logical
    )
    assert st["total_bytes"] == offset + rx + logical <= caps["staging_budget_bytes"]
    assert all(
        w["input_bytes"] <= caps["max_tx_packet_bytes"]
        and w["output_bytes"] <= caps["max_rx_packet_bytes"]
        for w in schedule["works"]
    )
    return dict(
        works=len(coords),
        tx_bytes=offset,
        rx_bytes=rx,
        logical_bytes=logical,
        total_bytes=offset + rx + logical,
    )


def run_synthetic():
    sys.path.insert(0, str(ROOT / "scripts/model_preparation"))
    from compile_work_schedule import compile_schedule
    from reference_pack import pack, unpack

    a, b, z, y = synthetic_oracle()
    schedule = compile_schedule(9, 65, 10)
    check_schedule(schedule, a, b, z, y)
    assembled = np.zeros_like(y)
    for work in schedule["works"]:
        actual = pack(work, a, b, z)
        assert actual == oracle_packet(a, b, z, work["m0"], work["n0"])
        m0, n0 = work["m0"], work["n0"]
        mv, nv = work["m_valid"], work["n_valid"]
        unpack(work, y[m0 : m0 + mv, n0 : n0 + nv].tobytes(), assembled)
    np.testing.assert_array_equal(assembled, y)
    # Separate changed dynamic parameter, including every masked location.
    for za in (0, 255):
        for w in schedule["works"]:
            assert pack(w, a, b, za) == oracle_packet(a, b, za, w["m0"], w["n0"])
    try:
        compile_schedule(32, 2432, 192, staging_limit=1)
    except ValueError:
        pass
    else:
        raise AssertionError("insufficient staging accepted")
    return {
        "shape": [9, 65, 10],
        "works": len(schedule["works"]),
        "zero_points": [193, 0, 255],
        "capacity_rejected": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((args.bundle / "manifest.json").read_text(encoding="utf-8"))
    sys.path.insert(0, str(ROOT / "scripts/model_preparation"))
    from validate_bundle import validate_bundle

    validate_bundle(args.bundle)
    for name, meta in manifest["files"].items():
        path = args.bundle / name
        assert path.stat().st_size == meta["bytes"] and digest(path) == meta["sha256"]
    assert manifest["model"]["sha256"] == digest(MODEL)
    assert manifest["capture"]["sha256"] == digest(CAPTURE)
    assert manifest["profile"]["sha256"] == digest(PROFILE_PATH)
    results = {}
    for prefix, a, b, za, y in operands():
        directory = args.bundle / ("ffn3" if prefix == "ffn" else prefix)
        schedule = json.loads((directory / "schedule.json").read_text(encoding="utf-8"))
        tx = (directory / "input_packets.bin").read_bytes()
        output = (directory / "output_packets.bin").read_bytes()
        results[prefix] = check_schedule(schedule, a, b, za, y, tx, output)
    result = {
        "status": "PASS",
        "scope": "independent host byte and INT64 oracle",
        "command": sys.argv,
        "platform": platform.platform(),
        "python": sys.version,
        "verifier_sha256": digest(Path(__file__)),
        "profile_sha256": digest(PROFILE_PATH),
        "model_sha256": digest(MODEL),
        "capture_sha256": digest(CAPTURE),
        "manifest_sha256": digest(args.bundle / "manifest.json"),
        "real": results,
        "synthetic": run_synthetic(),
        "negative_cases": negative_cases(args.bundle, args.output.parent / "negative"),
        "m8_replay": replay_decoded(args.bundle, args.output.parent / "replay"),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print(json.dumps(result, indent=2))


def replay_decoded(bundle, destination):
    """Convert four corners per projection from packet bytes into M8 logical BFM."""
    inputs = []
    for name in ("out", "ffn3"):
        d = bundle / name
        inputs.append(
            (
                json.loads((d / "schedule.json").read_text()),
                (d / "input_packets.bin").read_bytes(),
                (d / "output_packets.bin").read_bytes(),
            )
        )
    dims = inputs[0][0]["gemm"]
    stride = len(tile_origins(dims["m"], dims["n"]))
    tile_columns = (dims["n"] + N_TILE - 1) // N_TILE
    corners = (0, tile_columns - 1, stride - tile_columns, stride - 1)
    choices = [(i, j) for j in corners for i in (0, 1)] + [(0, 0)]
    destination.mkdir(parents=True, exist_ok=False)
    stim = destination / "vectors.txt"
    with stim.open("w", encoding="ascii") as f:
        f.write(f"{len(choices)}\n")
        for bi, wi in choices:
            schedule, tx, outs = inputs[bi]
            w = schedule["works"][wi]
            packet = tx[w["tx_slot_offset"] : w["tx_slot_offset"] + w["input_bytes"]]
            result_offset = sum(x["output_bytes"] for x in schedule["works"][:wi])
            result = np.frombuffer(
                outs[result_offset : result_offset + w["output_bytes"]], dtype="<i4"
            )
            f.write(
                f"{bi*stride+wi} {w['m0']} {w['n0']} {packet[0]} {w['slice_count']}\n"
            )
            for v in result:
                f.write(f"{int(v)}\n")
            for s in range(w["slice_count"]):
                sa, sb = w["segments"][1 + 2 * s : 3 + 2 * s]
                kv = sa["valid_dims"][1]
                f.write(f"{s} {sa['k0']} {kv} {int(s==w['slice_count']-1)}\n")
                for q in range(kv):
                    av = sum(
                        packet[sa["byte_offset"] + r * K_TILE + q] << (8 * r)
                        for r in range(M_TILE)
                    )
                    bv = sum(
                        packet[sb["byte_offset"] + q * N_TILE + c] << (8 * c)
                        for c in range(N_TILE)
                    )
                    f.write(f"{av:0{2*M_TILE}x} {bv:0{2*N_TILE}x}\n")
    exe = destination / "replay.vvp"
    sources = [
        ROOT / "pl/tb/compute/tb_projection_replay.sv",
        ROOT / "pl/rtl/compute/compute_engine_top.sv",
        ROOT / "pl/rtl/compute/systolic_array.sv",
    ]
    compiler, simulator = shutil.which("iverilog"), shutil.which("vvp")
    if not compiler or not simulator:
        raise RuntimeError("iverilog and vvp must be on PATH")
    params = {
        "M_ROWS": M_TILE,
        "N_COLS": N_TILE,
        "MAX_SLICE_K": K_TILE,
        "MAX_TOTAL_K": TILE["max_total_k"],
        "ACC_WIDTH": TILE["acc_bits"],
    }
    cmd = [
        compiler,
        "-g2012",
        "-s",
        "tb_projection_replay",
        *(f"-Ptb_projection_replay.{name}={value}" for name, value in params.items()),
        "-o",
        str(exe),
        *[str(p) for p in sources],
    ]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (destination / "compile.log").write_text(r.stdout, encoding="utf-8")
    if r.returncode:
        raise RuntimeError("RTL compile failed")
    cmd2 = [simulator, str(exe), "+STIM=" + stim.resolve().as_posix()]
    r = subprocess.run(
        cmd2, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    (destination / "simulation.log").write_text(r.stdout, encoding="utf-8")
    if r.returncode or "PASS projection replay works=9" not in r.stdout:
        raise RuntimeError("RTL replay failed: " + r.stdout[-1000:])
    return {
        "status": "PASS",
        "scope": "decoded packet to M8 logical interface",
        "works": len(choices),
        "output_elements": len(choices) * M_TILE * N_TILE,
        "compile_command": cmd,
        "simulation_command": cmd2,
        "exit_code": r.returncode,
        "source_sha256": {
            str(path.relative_to(ROOT)): digest(path) for path in sources
        },
        "fixture_sha256": digest(stim),
    }


def negative_cases(bundle, destination):
    validator = ROOT / "scripts/model_preparation/validate_bundle.py"
    expected_errors = {
        "packet_byte": "bundle file identity mismatch",
        "segment_offset": "schedule is not canonical",
        "duplicate_work": "schedule is not canonical",
        "source_hash": "source identity mismatch",
        "inventory": "bundle inventory mismatch",
        "duplicate_block": "bundle blocks mismatch",
        "schema_version": "invalid bundle state",
        "block_length": "block summary mismatch",
    }
    destination.mkdir(parents=True, exist_ok=False)
    results = {}
    for case in expected_errors:
        target = destination / case
        shutil.copytree(bundle, target)
        manifest_path = target / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if case == "packet_byte":
            p = target / "out/input_packets.bin"
            data = bytearray(p.read_bytes())
            data[10] ^= 1
            p.write_bytes(data)
        elif case in ("segment_offset", "duplicate_work"):
            p = target / "out/schedule.json"
            schedule = json.loads(p.read_text(encoding="utf-8"))
            if case == "segment_offset":
                schedule["works"][0]["segments"][1]["byte_offset"] += 1
            else:
                schedule["works"][1]["work_id"] = 0
            p.write_text(json.dumps(schedule), encoding="utf-8")
            manifest["files"]["out/schedule.json"] = {
                "bytes": p.stat().st_size,
                "sha256": digest(p),
            }
        elif case == "source_hash":
            manifest["model"]["sha256"] = "0" * 64
        elif case == "inventory":
            del manifest["files"]["out/input_packets.bin"]
        elif case == "duplicate_block":
            manifest["blocks"][1] = manifest["blocks"][0]
        elif case == "schema_version":
            manifest["schema_version"] += 1
        elif case == "block_length":
            manifest["blocks"][0]["input_packet_bytes"] += 1
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(validator), str(target)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        (destination / (case + ".log")).write_text(r.stdout, encoding="utf-8")
        assert (
            r.returncode != 0 and expected_errors[case] in r.stdout
        ), f"unexpected validator outcome for {case}: {r.stdout}"
        results[case] = r.returncode
    return results


if __name__ == "__main__":
    main()
