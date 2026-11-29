#!/usr/bin/env python3
"""Independent throughput baseline from the frozen activation and original ONNX."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tiles(m, n, cols):
    return [(i, j) for i in range(0, m, 16) for j in range(0, n, cols)]


def ledger(nworks, rows, cols, k, bbits, cycles=None):
    slices = (k + 63) // 64
    a_bytes = nworks * slices * rows * 64
    b_bytes = nworks * slices * cols * 64 * bbits // 8
    param = nworks * 8
    rx = nworks * rows * cols * 4
    return dict(works=nworks, slices=nworks*slices, k_fire=nworks*k, committed=nworks*k,
                macs=nworks*rows*cols*k, results=nworks*rows*cols,
                tx_parameter_bytes=param, tx_a_bytes=a_bytes, tx_b_bytes=b_bytes,
                tx_bytes=param+a_bytes+b_bytes, rx_bytes=rx,
                tx_beats=(param+a_bytes+b_bytes)//8, rx_beats=rx//8,
                rtl_work_cycles=cycles)


def validate_w8(directory, a, b, za, golden):
    schedule = json.loads((directory / "schedule.json").read_text())
    tx = (directory / "input_packets.bin").read_bytes()
    rx = (directory / "output_packets.bin").read_bytes()
    expected_rx = bytearray()
    coordinates = tiles(a.shape[0], b.shape[1], 16)
    assert [(w["m0"], w["n0"]) for w in schedule["works"]] == coordinates
    for work, (m0, n0) in zip(schedule["works"], coordinates):
        packet = bytearray([za, 0, 0, 0, 0, 0, 0, 0])
        for k0 in range(0, a.shape[1], 64):
            packet.extend(a[m0:m0+16, k0:k0+64].tobytes())
            packet.extend(b[k0:k0+64, n0:n0+16].tobytes())
        offset = work["tx_slot_offset"]
        assert len(packet) == work["input_bytes"]
        assert tx[offset:offset+len(packet)] == packet, (directory, m0, n0)
        assert not any(tx[offset+len(packet):offset+work["tx_slot_bytes"]])
        expected_rx.extend(golden[m0:m0+16, n0:n0+16].astype("<i4").tobytes())
    assert rx == expected_rx, directory


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--w8-bundle", type=Path, required=True)
    parser.add_argument("--w4-reference", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    graph = onnx.load(args.model).graph
    inits = {t.name: numpy_helper.to_array(t) for t in graph.initializer}
    nodes = {n.name: n for n in graph.node}
    cap = np.load(args.capture, allow_pickle=False)
    records = {k: {} for k in ("w8_full", "w4_full_compact_candidate", "w4_full_expanded_model", "w4_four_replay")}
    vectors = ["4"]
    fp64_tie_differences = {}
    for node_name, key, dirname, cycles in [
        ("/out/MatMul_quant", "out", "p1", 3323+3324),
        ("/feed_forward3/out_proj/MatMul_quant", "ffn", "p2", 1252+1252),
    ]:
        b = inits[nodes[node_name].input[1]]
        a = cap[key+"_a"].reshape(-1, b.shape[0])
        za = int(cap[key+"_za"])
        assert a.dtype == np.uint8 and b.dtype == np.int8
        m, k, n = *a.shape, b.shape[1]
        assert m % 16 == k % 64 == n % 32 == 0
        centered = a.astype(np.int64) - za
        g8 = centered @ b.astype(np.int64)
        validate_w8(args.w8_bundle / dirname, a, b, za, g8)
        # The baseline freezes the legacy FP64 rounding order. Compare exact rational rounding separately.
        b64 = b.astype(np.int64)
        peak = np.maximum(np.max(np.abs(b64), axis=0), 1)
        rational = np.sign(b64) * ((14*np.abs(b64) + peak) // (2*peak))
        scales = np.where(np.max(np.abs(b64), axis=0) == 0, 1.0, peak / 7.0)
        scaled = b.astype(np.float64) / scales
        q = (np.sign(scaled) * np.floor(np.abs(scaled) + 0.5)).astype(np.int64).clip(-7, 7)
        fp64_tie_differences[key] = int(np.count_nonzero(q != rational))
        g4 = centered @ q
        np.save(args.out / f"{key}-w8-golden.npy", g8)
        np.save(args.out / f"{key}-w4-golden.npy", g4)
        records["w8_full"][key] = ledger(len(tiles(m,n,16)), 16, 16, k, 8)
        records["w4_full_compact_candidate"][key] = ledger(len(tiles(m,n,32)), 16, 32, k, 4)
        records["w4_full_expanded_model"][key] = ledger(len(tiles(m,n,32)), 16, 32, k, 8)
        # Four direct M8 works have no AXIS transport. Keep hypothetical bytes separate.
        row = ledger(2, 16, 32, k, 8, cycles)
        for name in tuple(row):
            if name.startswith(("tx_", "rx_")):
                row.pop(name)
        records["w4_four_replay"][key] = row
        for m0,n0 in [(0,0),(m-16,n-32)]:
            tag = (1 if key == "out" else 3) + int(m0 != 0)
            vectors.append(f"{tag} {m0} {n0} {za} {k//64}")
            vectors.extend(str(int(v)) for v in g4[m0:m0+16,n0:n0+32].flat)
            for sid,k0 in enumerate(range(0,k,64)):
                vectors.append(f"{sid} {k0} 64 {int(k0+64==k)}")
                for col in range(k0,k0+64):
                    av = int.from_bytes(a[m0:m0+16,col].tobytes(), "little")
                    bv = int.from_bytes(q[col,n0:n0+32].astype(np.int8).tobytes(), "little")
                    vectors.append(f"{av:08x} {bv:08x}")
    probe = args.out / "w4-vectors.txt"
    with probe.open("w", encoding="ascii", newline="\n") as stream:
        stream.write("\n".join(vectors)+"\n")
    assert sha(probe) == sha(args.w4_reference), "independent W4 replay differs"
    for record in records.values():
        record["total"] = {name: sum(row[name] for row in (record["out"],record["ffn"]))
                           for name, value in record["out"].items() if value is not None}
    w8 = records["w8_full"]["total"]
    assert [w8[k] for k in ("macs","works","tx_bytes","rx_bytes")] == [18874368,48,2359680,49152]
    files = [args.model,args.capture,args.w4_reference,probe,*sorted(args.out.glob("*.npy"))]
    files.extend(args.w8_bundle / name for name in ("manifest.json","schedule_profile.json","control_profile.json",
        "generated/p1006_reference_constants.sv","p1/schedule.json","p2/schedule.json",
        "p1/input_packets.bin","p1/output_packets.bin","p2/input_packets.bin","p2/output_packets.bin"))
    (args.out / "ledger.json").write_text(json.dumps({"inputs_and_golden_sha256": {str(p):sha(p) for p in files},
        "fp64_vs_rational_tie_differences":fp64_tie_differences, "scopes":records},indent=2)+"\n",encoding="utf-8")
    print("PASS: 48 W8 TX/RX packets and four W4 replay works match independent oracle")


if __name__ == "__main__":
    main()


