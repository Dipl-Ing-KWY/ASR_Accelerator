"""Derive the T5 single-panel replay oracle from the independent T0a W8 baseline."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(path, hashes):
    data = path.read_bytes()
    if digest(data) != hashes[str(path)]:
        raise ValueError(f"frozen input mismatch: {path}")
    return data


class Panel:
    """Host reference of one pending/committed panel, independent of RTL addresses."""

    def __init__(self):
        self.invalidate()

    def invalidate(self):
        self.pending = None
        self.key = None
        self.slices = None

    def stage(self, key, slices):
        self.invalidate()
        self.pending = (key, slices)

    def retire(self):
        self.key, self.slices = self.pending
        self.pending = None

    def read(self, key):
        if self.key is None or self.key != key:
            raise LookupError("panel is absent or its identity differs")
        return self.slices


def expect_miss(cache, key):
    try:
        cache.read(key)
    except LookupError:
        return
    raise AssertionError("invalid cache access succeeded")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    hashes = json.loads(args.baseline.read_text())["inputs_and_golden_sha256"]
    args.out.mkdir(parents=True, exist_ok=False)
    cache = Panel()
    coverage = set()
    ledger = []
    tx = bytearray()
    rx = bytearray()
    for generation, node in enumerate(("p1", "p2"), start=1):
        root = args.bundle / node
        schedule = json.loads(checked(root / "schedule.json", hashes))
        frozen_tx = checked(root / "input_packets.bin", hashes)
        frozen_rx = checked(root / "output_packets.bin", hashes)
        k = schedule["gemm"]["k"]
        for work in schedule["works"]:
            m0, n0 = work["m0"], work["n0"]
            offset = work["tx_slot_offset"]
            original = frozen_tx[offset:offset + work["input_bytes"]]
            assert len(original) == 8 + 2 * 16 * k
            param = original[:8]
            key = (hashes[str(args.bundle / "schedule_profile.json")],
                   node, generation, m0, 16, k, "u8", param[0])
            chunks = range(8, len(original), 2048)
            a_slices = tuple(original[i:i + 1024] for i in chunks)
            b_slices = tuple(original[i + 1024:i + 2048] for i in chunks)
            fill = n0 == 0
            if fill:
                cache.stage(key, a_slices)
                expect_miss(cache, key)
                coverage.add("unretired_fill")
                source_a = a_slices
                packet = original
            else:
                source_a = cache.read(key)
                assert source_a == a_slices
                packet = param + b"".join(b_slices)
                # Under each supported identity mutation the same address/slices are stale.
                mutations = {"profile": (0, "other"), "node": (1, "other"),
                             "generation": (2, generation + 1), "m0": (3, m0 ^ 16),
                             "m_valid": (4, 15), "k": (5, k - 64),
                             "signedness": (6, "s8"), "za": (7, param[0] ^ 1)}
                for name, (index, different) in mutations.items():
                    replacement = key[:index] + (different,) + key[index + 1:]
                    expect_miss(cache, replacement)
                    coverage.add(name)
            a = np.concatenate([np.frombuffer(a_slice, dtype=np.uint8).reshape(16, 64)
                                for a_slice in source_a], axis=1)
            b = np.concatenate([np.frombuffer(b_slice, dtype=np.int8).reshape(64, 16)
                                for b_slice in b_slices], axis=0)
            result = ((a.astype(np.int64) - param[0]) @ b.astype(np.int64)).astype("<i4").tobytes()
            old_output = work["work_id"] * 1024
            assert result == frozen_rx[old_output:old_output + 1024], (node, m0, n0)
            if fill:
                cache.retire()
                assert cache.read(key) == a_slices
            ledger.append({"node":node,"generation":generation,"m0":m0,"n0":n0,"k":k,
                           "mode":"FILL" if fill else "HIT","key":key,
                           "tx_offset":len(tx),"tx_bytes":len(packet),
                           "rx_offset":len(rx),"rx_bytes":len(result)})
            tx.extend(packet)
            rx.extend(result)

        for why in ("cancel", "reset", "fault", "job_end"):
            test_cache = Panel()
            test_cache.stage(key, a_slices)
            test_cache.retire()
            test_cache.invalidate()
            expect_miss(test_cache, key)
            coverage.add(why)
        cache.invalidate()
    assert sum(entry["mode"] == "FILL" for entry in ledger) == 4
    assert (len(ledger),len(tx),len(rx)) == (48,1278336,49152)
    (args.out / "input.bin").write_bytes(tx)
    (args.out / "golden.bin").write_bytes(rx)
    data = {"work_count":len(ledger),"fill_count":4,"hit_count":44,"tx_bytes":len(tx),
            "rx_bytes":len(rx),"input_sha256":digest(tx),"golden_sha256":digest(rx),
            "reference_negative_cases":sorted(coverage),"works":ledger}
    (args.out / "ledger.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in data.items() if k != "works"}))


if __name__ == "__main__":
    main()
