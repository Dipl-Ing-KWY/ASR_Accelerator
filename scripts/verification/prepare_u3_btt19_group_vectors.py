"""Prepare immutable independent U0a U3/BTT19 simulator vectors."""
import argparse
import hashlib
import json
from pathlib import Path

INPUT_SHA = "ccfe2b85f94f8248a55e5154ba9cef44398d4ecc7c253c47509f2848e10c5132"
GOLDEN_SHA = "ccee74d3d9602aa19ad8ab93e8d9a5aae26aa00b1383a71a09da26738a6db487"
GROUPS = [
    {"selector": 0x80000010, "first_work": 0, "tx_offset": 0, "tx_bytes": 505952, "rx_offset": 0, "rx_bytes": 12288},
    {"selector": 0x80000011, "first_work": 12, "tx_offset": 505952, "tx_bytes": 505952, "rx_offset": 12288, "rx_bytes": 12288},
    {"selector": 0x80000012, "first_work": 24, "tx_offset": 1011904, "tx_bytes": 133216, "rx_offset": 24576, "rx_bytes": 12288},
    {"selector": 0x80000013, "first_work": 36, "tx_offset": 1145120, "tx_bytes": 133216, "rx_offset": 36864, "rx_bytes": 12288},
]

def sha(data):
    return hashlib.sha256(data).hexdigest()

def write_words(path, data, word_bytes):
    if len(data) % word_bytes:
        raise ValueError(f"{path}: byte count is not divisible by word size")
    with path.open("w", encoding="ascii", newline="\n") as out:
        for offset in range(0, len(data), word_bytes):
            value = int.from_bytes(data[offset:offset + word_bytes], "little")
            out.write(f"{value:0{word_bytes * 2}x}\n")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oracle-dir", type=Path, required=True)
    parser.add_argument("--group-ledger", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    tx = (args.oracle_dir / "input.bin").read_bytes()
    rx = (args.oracle_dir / "golden.bin").read_bytes()
    ledger = json.loads((args.oracle_dir / "ledger.json").read_bytes())
    if sha(tx) != INPUT_SHA or sha(rx) != GOLDEN_SHA:
        raise SystemExit("U0a input/golden SHA-256 mismatch")
    if sha(tx) != ledger["input_sha256"] or sha(rx) != ledger["golden_sha256"]:
        raise SystemExit("U0a ledger identity mismatch")
    if len(tx) != 1278336 or len(rx) != 49152 or len(ledger["works"]) != 48:
        raise SystemExit("U0a vector dimensions differ from frozen BTT19 contract")
    group_ledger = json.loads(args.group_ledger.read_bytes())
    if len(group_ledger["candidate_btt19"]) != len(GROUPS):
        raise SystemExit("frozen BTT19 group ledger must have four rows")
    for group, expected in zip(GROUPS, group_ledger["candidate_btt19"]):
        if group["tx_offset"] + group["tx_bytes"] > len(tx) or group["rx_offset"] + group["rx_bytes"] > len(rx):
            raise SystemExit("group interval exceeds frozen vector")
        tx_slice = tx[group["tx_offset"]:group["tx_offset"] + group["tx_bytes"]]
        rx_slice = rx[group["rx_offset"]:group["rx_offset"] + group["rx_bytes"]]
        if (len(tx_slice), len(rx_slice), sha(tx_slice), sha(rx_slice)) != (
                expected["tx_bytes"], expected["rx_bytes"], expected["tx_sha256"], expected["rx_sha256"]):
            raise SystemExit(f"selector {group['selector']:#010x}: independent group slice mismatch")
    args.out_dir.mkdir(parents=True, exist_ok=False)
    write_words(args.out_dir / "packet.hex", tx, 8)
    write_words(args.out_dir / "golden.hex", rx, 4)
    metadata = {
        "source": str(args.oracle_dir.resolve()), "input_sha256": sha(tx),
        "golden_sha256": sha(rx), "tx_bytes": len(tx), "rx_bytes": len(rx),
        "groups": GROUPS,
    }
    (args.out_dir / "vectors.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(f"PASS prepared U0a vectors groups=4 tx={len(tx)} ({len(tx)//8} beats) rx={len(rx)} ({len(rx)//4} INT32) input_sha256={sha(tx)} golden_sha256={sha(rx)}")
    for group in GROUPS:
        print(f"PASS selector={group['selector']:#010x} tx={group['tx_bytes']} rx={group['rx_bytes']}")

if __name__ == "__main__":
    main()
