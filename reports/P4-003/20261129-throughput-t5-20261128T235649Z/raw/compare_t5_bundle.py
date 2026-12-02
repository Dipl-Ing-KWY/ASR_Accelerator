"""Check each T5 generated transaction against the independent W8 replay oracle."""
import hashlib
import json
from pathlib import Path
import sys


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    candidate, oracle = map(Path, sys.argv[1:])
    reference = json.loads((oracle / "ledger.json").read_text())
    reference_tx = (oracle / "input.bin").read_bytes()
    reference_rx = (oracle / "golden.bin").read_bytes()
    assert sha(reference_tx) == reference["input_sha256"]
    assert sha(reference_rx) == reference["golden_sha256"]
    table = json.loads((candidate / "work_table.json").read_text())
    control = json.loads((candidate / "control_profile.json").read_text())
    assert table == control["works"] and len(table) == 48
    assert (control["constants"]["ABI_VERSION"],control["constants"]["BUILD_ID"],
            control["constants"]["CONFIG_ID"]) == (0x80000002,0xF6050001,0xF6050301)
    for block, dirname in enumerate(("p1","p2"), 1):
        root = candidate / dirname
        schedule = json.loads((root / "schedule.json").read_text())
        tx = (root / "input_packets.bin").read_bytes()
        rx = (root / "output_packets.bin").read_bytes()
        span = slice((block-1)*24, block*24)
        for work, expected, row in zip(schedule["works"], reference["works"][span], table[span], strict=True):
            start, size = work["tx_slot_offset"], work["input_bytes"]
            ref, out = expected["tx_offset"], expected["rx_offset"]
            work_id = work["work_id"]
            assert (row["block_id"],row["work_id"],row["expect_in_bytes"]) == (block,work_id,size)
            assert row["cache_cmd"] == (1 if expected["mode"] == "FILL" else 2)
            assert row["job_last"] == int(work_id == 23)
            assert tx[start:start+size] == reference_tx[ref:ref+size]
            assert not any(tx[start+size:start+work["tx_slot_bytes"]])
            assert rx[work_id*1024:(work_id+1)*1024] == reference_rx[out:out+1024]
    print("PASS T5 generation: all 48 cache commands, packet bytes and outputs")


if __name__ == "__main__":
    main()
