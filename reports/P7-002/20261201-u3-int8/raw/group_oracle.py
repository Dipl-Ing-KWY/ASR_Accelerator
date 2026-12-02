"""Derive group payloads and matrix order from the frozen independent U0a ledger."""
import argparse
import hashlib
import json
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def group(works, tx, rx, btt_bits):
    first = works[0]
    assert first["mode"] == "FILL"
    assert all(w["key"] == first["key"] and w["mode"] == "HIT" for w in works[1:])
    assert [w["n0"] for w in works] == list(range(0, 16 * len(works), 16))
    tx_start, rx_start = first["tx_offset"], first["rx_offset"]
    tx_end, rx_end = tx_start, rx_start
    for w in works:
        assert (w["tx_offset"], w["rx_offset"]) == (tx_end, rx_end)
        tx_end += w["tx_bytes"]
        rx_end += w["rx_bytes"]
    assert tx_end <= len(tx) and rx_end <= len(rx)
    frame, answer = tx[tx_start:tx_end], rx[rx_start:rx_end]
    assert 0 < len(frame) < (1 << btt_bits) and 0 < len(answer) < (1 << btt_bits)
    assert len(frame) % 8 == 0 and len(answer) % 8 == 0
    return {
        "node": first["node"], "m0": first["m0"], "works": len(works),
        "tx_bytes": len(frame), "rx_bytes": len(answer),
        "tx_work_last_beats": [(w["tx_offset"] + w["tx_bytes"] - tx_start) // 8 - 1
                               for w in works],
        "rx_work_last_beats": [(w["rx_offset"] + w["rx_bytes"] - rx_start) // 8 - 1
                               for w in works],
        "tx_external_last_beat": len(frame) // 8 - 1,
        "rx_external_last_beat": len(answer) // 8 - 1,
        "tx_sha256": digest(frame), "rx_sha256": digest(answer),
    }


def aggregate(works, rx):
    mat = bytearray(32 * 192 * 4)
    seen = set()
    for w in works:
        tile = (w["m0"], w["n0"])
        assert tile not in seen
        seen.add(tile)
        for row in range(16):
            src = w["rx_offset"] + row * 64
            dst = (192 * (w["m0"] + row) + w["n0"]) * 4
            mat[dst:dst + 64] = rx[src:src + 64]
    assert seen == {(m, n) for m in (0, 16) for n in range(0, 192, 16)}
    return digest(mat)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("oracle_dir", type=Path)
    args = parser.parse_args()
    ledger = json.loads((args.oracle_dir / "ledger.json").read_bytes())
    tx = (args.oracle_dir / "input.bin").read_bytes()
    rx = (args.oracle_dir / "golden.bin").read_bytes()
    assert digest(tx) == ledger["input_sha256"] and digest(rx) == ledger["golden_sha256"]
    works = ledger["works"]
    assert len(works) == 48
    four = [group(works[i:i + 12], tx, rx, 19) for i in range(0, 48, 12)]
    assert sum(g["tx_bytes"] for g in four) == len(tx)
    assert sum(g["rx_bytes"] for g in four) == len(rx)
    try:
        group(works[:12], tx, rx, 17)
    except AssertionError:
        pass
    else:
        raise AssertionError("OUT full panel unexpectedly fits BTT17")
    print(json.dumps({
        "trial_btt17": group(works[:2], tx, rx, 17),
        "candidate_btt19": four,
        "row_major_sha256": [aggregate(works[:24], rx), aggregate(works[24:], rx)],
    }, indent=2))


if __name__ == "__main__":
    main()
