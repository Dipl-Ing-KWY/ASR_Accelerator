"""Repack the hash-locked real T5 capture as offline U4 groups."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model_preparation"))
from generate_u4_ab_group_profile import TILE, groups, pack_header  # noqa: E402
from prepare_u3_btt19_group_vectors import GOLDEN_SHA, INPUT_SHA, write_words  # noqa: E402


SLICE_K = 64
BLOCK_BYTES = TILE * SLICE_K
TILE_BYTES = TILE * TILE * 4


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unpack_projection(rows, tx, k):
    if len(rows) != 24:
        raise ValueError("T5 reference must contain two M panels and twelve N panels")
    activations = []
    weights = []
    za = rows[0]["key"][-1]
    for index, row in enumerate(rows):
        m, n = divmod(index, 12)
        has_a = n == 0
        start = row["tx_offset"]
        packet = tx[start:start + row["tx_bytes"]]
        if (row["m0"], row["n0"], row["k"], row["mode"], packet[0]) != (
                m * TILE, n * TILE, k, "FILL" if has_a else "HIT", za):
            raise ValueError("unexpected T5 reference work order or Za")
        stride = BLOCK_BYTES * (2 if has_a else 1)
        if len(packet) != 8 + k // SLICE_K * stride:
            raise ValueError("unexpected T5 packet length")
        if has_a:
            panel = bytearray(TILE * k)
        b_panel = bytearray()
        for k0 in range(0, k, SLICE_K):
            start = 8 + (k0 // SLICE_K) * stride
            if has_a:
                for lane in range(TILE):
                    row_off = start + lane * SLICE_K
                    dst = lane * k + k0
                    panel[dst:dst + SLICE_K] = packet[row_off:row_off + SLICE_K]
                start += BLOCK_BYTES
            b_panel.extend(packet[start:start + BLOCK_BYTES])
        if has_a:
            activations.append(bytes(panel))
        if m == 0:
            weights.append(bytes(b_panel))
        elif b_panel != weights[n]:
            raise ValueError("T5 repeats different B values across M tiles")
    return activations, weights, za


def prepare(oracle_dir, out_dir):
    tx = (oracle_dir / "input.bin").read_bytes()
    rx = (oracle_dir / "golden.bin").read_bytes()
    ledger = json.loads((oracle_dir / "ledger.json").read_bytes())
    if (digest(tx), digest(rx)) != (INPUT_SHA, GOLDEN_SHA) or len(ledger["works"]) != 48:
        raise ValueError("U0a oracle identity mismatch")
    if (ledger["input_sha256"], ledger["golden_sha256"]) != (INPUT_SHA, GOLDEN_SHA):
        raise ValueError("U0a ledger identity mismatch")
    out_dir.mkdir(parents=True, exist_ok=False)
    frames, results, table = [], [], []
    for group in groups():
        ordinal = group["group"]
        projection = group["projection"]
        work0 = (projection - 1) * 24
        if ordinal == 0:
            activations, weights, za = unpack_projection(ledger["works"][work0:work0 + 24], tx, group["k"])
        ns = range(group["first_n"], group["first_n"] + group["n_count"])
        payload = b"".join(activations if ordinal == 0 else ()) + b"".join(weights[n] for n in ns)
        packet = pack_header(group, za, projection) + payload
        golden = b"".join(rx[i * TILE_BYTES:(i + 1) * TILE_BYTES]
                          for n in ns for m in range(2) for i in [work0 + m * 12 + n])
        if len(packet) != group["tx_bytes"] or len(golden) != group["rx_bytes"]:
            raise ValueError("packed group does not match the fixed U4 table")
        name = f"{group['name']}-{ordinal}"
        (out_dir / f"{name}.bin").write_bytes(packet)
        (out_dir / f"{name}.rx.bin").write_bytes(golden)
        frames.append(packet)
        results.append(golden)
        table.append(dict(group, tx_sha256=digest(packet), rx_sha256=digest(golden)))
    write_words(out_dir / "packet.hex", b"".join(frames), 8)
    write_words(out_dir / "golden.hex", b"".join(results), 4)
    metadata = dict(input_sha256=INPUT_SHA, golden_sha256=GOLDEN_SHA, groups=table)
    (out_dir / "vectors.json").write_bytes((json.dumps(metadata, indent=2) + "\n").encode("ascii"))
    for row in table:
        print(f"prepared {row['name']}:{row['group']} TX={row['tx_bytes']} RX={row['rx_bytes']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oracle-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.oracle_dir, args.out_dir)


if __name__ == "__main__":
    main()
