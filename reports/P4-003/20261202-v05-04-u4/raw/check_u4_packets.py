#!/usr/bin/env python3
"""Independent byte, INT64, output-order, and A-cache lifecycle checker for U4."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path
import tempfile

import numpy as np


HEADER = struct.Struct("<4sBBBBHHHHIIQ")
PROJECTIONS = (
    # name, selector base, Za file, K, generation
    ("out", 0, "p1.za.txt", 2432, 1),
    ("ffn3", 1, "p2.za.txt", 640, 2),
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def load_inputs(fixture: Path, oracle: Path, name: str, k: int):
    a = np.fromfile(fixture / f"p{'1' if name == 'out' else '2'}.a.bin", dtype=np.uint8)
    b = np.fromfile(fixture / f"p{'1' if name == 'out' else '2'}.b.bin", dtype=np.int8)
    require(a.size == 32 * k, f"{name}: A size {a.size} != {32*k}")
    require(b.size == k * 192, f"{name}: B size {b.size} != {k*192}")
    a = a.reshape(32, k)
    b = b.reshape(k, 192)
    za = int((fixture / ("p1.za.txt" if name == "out" else "p2.za.txt")).read_text().strip())
    golden = (oracle / "golden.bin").read_bytes()
    ledger = json.loads((oracle / "ledger.json").read_text(encoding="utf-8"))
    require(sha256(golden) == ledger["golden_sha256"], "U0a golden hash mismatch")
    return a, b, za, golden, ledger


def verify_u0a_fixture_provenance(fixture: Path, oracle: Path) -> dict:
    """Decode A/B directly from the frozen U0a TX stream and bind loose fixture files."""
    tx = (oracle / "input.bin").read_bytes()
    ledger = json.loads((oracle / "ledger.json").read_text(encoding="utf-8"))
    require(sha256(tx) == ledger["input_sha256"], "U0a TX input hash mismatch")
    decoded = {}
    for pi, (name, _, _, k, _) in enumerate(PROJECTIONS):
        EXPECTED_ZA[name] = int((fixture / f"p{pi + 1}.za.txt").read_text().strip())
        activations = np.zeros((32, k), dtype=np.uint8)
        weights = np.zeros((k, 192), dtype=np.int8)
        for row in ledger["works"][pi * 24:(pi + 1) * 24]:
            m0, n0 = row["m0"], row["n0"]
            fill = row["mode"] == "FILL"
            require(row["k"] == k and fill == (n0 == 0), f"{name}: invalid U0a schedule")
            packet = tx[row["tx_offset"]:row["tx_offset"] + row["tx_bytes"]]
            require(len(packet) == row["tx_bytes"] and packet[0] == EXPECTED_ZA[name],
                    f"{name}: truncated packet or Za mismatch")
            stride = 16 * 64 * (2 if fill else 1)
            require(k % 64 == 0 and len(packet) == 8 + (k // 64) * stride,
                    f"{name}: invalid U0a slice geometry")
            for si, k0 in enumerate(range(0, k, 64)):
                off = 8 + si * stride
                if fill:
                    a_slice = np.frombuffer(packet[off:off + 1024], dtype=np.uint8).reshape(16, 64)
                    activations[m0:m0 + 16, k0:k0 + 64] = a_slice
                    off += 1024
                b_slice = np.frombuffer(packet[off:off + 1024], dtype=np.int8).reshape(64, 16)
                prior = weights[k0:k0 + 64, n0:n0 + 16]
                if m0 == 0:
                    weights[k0:k0 + 64, n0:n0 + 16] = b_slice
                else:
                    require(np.array_equal(prior, b_slice), f"{name}: repeated B panel changed")
        actual_a = (fixture / f"p{pi + 1}.a.bin").read_bytes()
        actual_b = (fixture / f"p{pi + 1}.b.bin").read_bytes()
        require(actual_a == activations.tobytes(order="C"), f"{name}: fixture A not from U0a input")
        require(actual_b == weights.tobytes(order="C"), f"{name}: fixture B not from U0a input")
        decoded[name] = {"a_bytes": len(actual_a), "a_sha256": sha256(actual_a),
                         "b_bytes": len(actual_b), "b_sha256": sha256(actual_b),
                         "source_tx_sha256": sha256(tx)}
    return decoded


def expected_group(a, b, za, golden, projection_index: int, group: int):
    k = a.shape[1]
    panels_a = [a[m:m + 16].copy(order="C") for m in (0, 16)]
    payload = bytearray()
    if group == 0:
        payload.extend(panels_a[0].tobytes())
        payload.extend(panels_a[1].tobytes())
    rx = bytearray()
    # N-major: each B panel is consumed for both retained M panels.
    for ni in range(group * 6, group * 6 + 6):
        bp = b[:, ni * 16:(ni + 1) * 16]
        payload.extend(bp.tobytes(order="C"))
        for mi, ap in enumerate(panels_a):
            tile = (ap.astype(np.int64) - za) @ bp.astype(np.int64)
            require(tile.shape == (16, 16), "bad computed tile shape")
            require(int(tile.min()) >= -(1 << 31) and int(tile.max()) < (1 << 31),
                    "INT32 range exceeded")
            tile_bytes = tile.astype("<i4").tobytes(order="C")
            work = (mi * 12 + ni) + projection_index * 24
            golden_tile = golden[work * 1024:(work + 1) * 1024]
            require(tile_bytes == golden_tile,
                    f"{PROJECTIONS[projection_index][0]} tile M{mi}/N{ni} differs from U0a golden")
            rx.extend(tile_bytes)
    return bytes(payload), bytes(rx)


def verify_packet(path: Path, name: str, projection_index: int, group: int,
                  generation: int, k: int, expected_payload: bytes):
    raw = path.read_bytes()
    require(len(raw) >= HEADER.size, f"{path.name}: truncated header")
    (magic, version, projection, group_id, za, hdr_k, first_n, n_count,
     flags, selector, payload_bytes, hdr_generation) = HEADER.unpack_from(raw)
    require(magic == b"ASR4", f"{path.name}: bad magic")
    require(version == 1, f"{path.name}: version {version}")
    require(projection == projection_index + 1, f"{path.name}: projection id {projection}")
    require(group_id == group, f"{path.name}: group {group_id}")
    require(za == EXPECTED_ZA[name], f"{path.name}: Za {za}")
    require(hdr_k == k, f"{path.name}: K {hdr_k}")
    require(first_n == group * 6, f"{path.name}: first_n {first_n}")
    require(n_count == 6, f"{path.name}: n_count {n_count}")
    require(flags == (1 if group == 0 else 0), f"{path.name}: A-load flags {flags}")
    require(selector == 0x80000020 + (projection_index * 2) + group,
            f"{path.name}: selector 0x{selector:08x}")
    require(payload_bytes == len(expected_payload), f"{path.name}: payload_bytes {payload_bytes}")
    require(hdr_generation == generation != 0, f"{path.name}: generation {hdr_generation}")
    actual_payload = raw[HEADER.size:]
    require(len(actual_payload) == payload_bytes, f"{path.name}: actual payload length")
    require(actual_payload == expected_payload, f"{path.name}: payload differs byte-for-byte")
    require(len(raw) == HEADER.size + len(expected_payload), f"{path.name}: packet length")
    return {"bytes": len(raw), "sha256": sha256(raw), "payload_sha256": sha256(actual_payload)}


EXPECTED_ZA = {}


class RetainedACache:
    """Independent state model for same-job group reuse and mandatory invalidation."""

    def __init__(self):
        self.generation = None
        self.valid = False

    def accept_group0(self, generation: int, retired_successfully: bool) -> None:
        self.valid = False
        if retired_successfully:
            self.generation = generation
            self.valid = True

    def accept_group1(self, generation: int) -> bool:
        return self.valid and self.generation == generation

    def invalidate(self, _reason: str) -> None:
        self.valid = False
        self.generation = None


def verify_lifecycle(generations: list[int]) -> dict:
    cache = RetainedACache()
    cache.accept_group0(generations[0], retired_successfully=True)
    require(cache.accept_group1(generations[0]), "same-job group1 must reuse retained A")
    cache.invalidate("job_end")
    require(not cache.accept_group1(generations[0]), "job_end left stale A reusable")
    cache.accept_group0(generations[0], retired_successfully=True)
    require(not cache.accept_group1(generations[0] + 1), "new generation reused stale A")
    cache.accept_group0(generations[0], retired_successfully=False)
    require(not cache.accept_group1(generations[0]), "unretired group0 published A")
    invalidations = {}
    for reason in ("cancel", "reset", "fault", "job_end", "rebind"):
        cache.accept_group0(generations[0], retired_successfully=True)
        cache.invalidate(reason)
        require(not cache.accept_group1(generations[0]), f"{reason} retained A")
        invalidations[reason] = "PASS"
    # A different projection's generation cannot claim the prior projection's panel.
    cache.accept_group0(generations[0], retired_successfully=True)
    require(not cache.accept_group1(generations[1]), "cross-projection generation accepted")
    return {"same_job_group1": "PASS", "stale_after_job_end": "PASS",
            "generation_mismatch": "PASS", "unretired_group0": "PASS",
            "invalidation_reasons": invalidations, "cross_projection": "PASS",
            "scope": "abstract generation/cache acceptance model; not RTL/M5 evidence"}


def verify_checker_rejects_bad_generation(packet_path: Path, name: str, projection_index: int,
                                          group: int, generation: int, k: int,
                                          expected_payload: bytes) -> dict:
    raw = bytearray(packet_path.read_bytes())
    fields = list(HEADER.unpack_from(raw))
    fields[-1] = generation + 1
    raw[:HEADER.size] = HEADER.pack(*fields)
    with tempfile.TemporaryDirectory(prefix="u4-bad-generation-") as temp_dir:
        bad_packet = Path(temp_dir) / packet_path.name
        bad_packet.write_bytes(raw)
        try:
            verify_packet(bad_packet, name, projection_index, group, generation, k, expected_payload)
        except AssertionError as error:
            require("generation" in str(error), f"unexpected rejection: {error}")
            return {"status": "PASS", "expected": "reject stale/mismatched group generation",
                    "observed": str(error)}
    raise AssertionError("checker accepted a group with the wrong trusted generation")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-dir", type=Path, required=True,
                        help="U0a binary fixture archive with p1/p2 A, B and Za")
    parser.add_argument("--oracle-dir", type=Path, required=True,
                        help="frozen U0a oracle directory containing golden.bin and ledger.json")
    parser.add_argument("--packet-dir", type=Path, required=True,
                        help="directory containing out-0.bin/out-1.bin/ffn3-0.bin/ffn3-1.bin")
    parser.add_argument("--rx-dir", type=Path, required=True,
                        help="directory containing matching *.rx.bin group outputs")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    packet_results = {}
    rx_results = {}
    expected_zas = []
    fixture_binding = verify_u0a_fixture_provenance(args.fixture_dir, args.oracle_dir)
    negative_generation = None
    for pi, (name, _, za_file, k, generation) in enumerate(PROJECTIONS):
        a, b, za, golden, ledger = load_inputs(args.fixture_dir, args.oracle_dir, name, k)
        EXPECTED_ZA[name] = za
        expected_zas.append(za)
        require(ledger["work_count"] == 48, "U0a ledger must contain 48 works")
        for group in (0, 1):
            payload, expected_rx = expected_group(a, b, za, golden, pi, group)
            packet_name = f"{name}-{group}.bin"
            rx_name = f"{name}-{group}.rx.bin"
            packet_results[packet_name] = verify_packet(
                args.packet_dir / packet_name, name, pi, group, generation, k, payload)
            if name == "out" and group == 1:
                negative_generation = verify_checker_rejects_bad_generation(
                    args.packet_dir / packet_name, name, pi, group, generation, k, payload)
            actual_rx = (args.rx_dir / rx_name).read_bytes()
            require(actual_rx == expected_rx, f"{rx_name}: INT32 output/order mismatch")
            require(len(actual_rx) == 12 * 1024, f"{rx_name}: output length {len(actual_rx)}")
            rx_results[rx_name] = {"bytes": len(actual_rx), "sha256": sha256(actual_rx),
                                   "tiles": 12, "int32_values": len(actual_rx) // 4}
    require(sum(x["bytes"] for x in packet_results.values()) == 688256,
            "aggregate packet bytes do not match frozen U4 two-group envelope")
    require(sum(x["bytes"] for x in rx_results.values()) == 49152,
            "aggregate RX bytes do not match 48 INT32 tiles")
    lifecycle = verify_lifecycle([PROJECTIONS[0][4], PROJECTIONS[1][4]])
    result = {
        "status": "PASS", "deployable": False,
        "snapshot": "4f3025799544900022f6c38c9523c648c648a224",
        "criteria": ["exact ASR4 header and payload bytes", "independent INT64 -> INT32 exact tiles",
                      "N-major output mapping", "all 48 tiles", "same-job A reuse and stale-job invalidation"],
        "projections": {"out": {"K": 2432, "Za": expected_zas[0], "groups": 2},
                        "ffn3": {"K": 640, "Za": expected_zas[1], "groups": 2}},
        "u0a_fixture_binding": fixture_binding,
        "packet_files": packet_results, "rx_files": rx_results,
        "packet_total_bytes": sum(x["bytes"] for x in packet_results.values()),
        "rx_total_bytes": sum(x["bytes"] for x in rx_results.values()),
        "rx_int32_tile_count": sum(x["tiles"] for x in rx_results.values()),
        "retained_a_lifecycle": lifecycle,
        "checker_negative_case": {"stale_group_generation": negative_generation},
        "limitations": ["host fixture/checker only", "no RTL, synthesis, route, board, or performance claim"],
    }
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
