#!/usr/bin/env python3
"""Compare public T5 HAL output bytes with independently reconstructed P1-006 oracle."""
import argparse
import hashlib
import json
import sys
from pathlib import Path


class EvidenceError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_projection(root: Path, node: str, ledger: dict, reference: bytes) -> dict:
    expected_rows = [row for row in ledger["works"] if row["node"] == node]
    require(len(expected_rows) == 24, f"{node}: independent T5 oracle does not have 24 rows")
    direct = (root / f"{node}.direct.bin").read_bytes()
    template = (root / f"{node}.template.bin").read_bytes()
    reused_path = root / f"{node}.reuse.bin"
    reused = reused_path.read_bytes() if reused_path.exists() else None
    require(len(direct) == len(template) == sum(row["tx_bytes"] for row in expected_rows),
            f"{node}: public HAL TX size differs from frozen FILL/HIT schedule")
    if reused is not None:
        require(len(reused) == len(direct), f"{node}: reused TX buffer size differs from direct preparation")
    text = (root / f"{node}.works.tsv").read_text(encoding="ascii").splitlines()
    require(text and text[0].split() ==
            ["index", "tx_offset", "tx_bytes", "rx_bytes", "m0", "n0", "m_valid", "n_valid"],
            f"{node}: malformed public HAL work table")
    require(len(text) == 25, f"{node}: public HAL did not emit 24 work records")
    local_offset = 0
    for index, (line, expected) in enumerate(zip(text[1:], expected_rows, strict=True)):
        fields = line.split()
        require(len(fields) == 8, f"{node}[{index}]: malformed work metadata")
        got = tuple(map(int, fields))
        oracle_start, length = expected["tx_offset"], expected["tx_bytes"]
        frozen = reference[oracle_start:oracle_start + length]
        require(len(frozen) == length, f"{node}[{index}]: P1-derived oracle slice is truncated")
        expected_meta = (index, local_offset, length, 1024, expected["m0"], expected["n0"], 16, 16)
        require(got == expected_meta, f"{node}[{index}]: public HAL metadata differs from oracle table")
        require(direct[local_offset:local_offset + length] == frozen,
                f"{node}[{index}]: direct PreparedJob packet differs byte-for-byte from P1-006 oracle")
        require(template[local_offset:local_offset + length] == frozen,
                f"{node}[{index}]: BuildPacketTemplate packet differs byte-for-byte from P1-006 oracle")
        if reused is not None:
            require(reused[local_offset:local_offset + length] == frozen,
                    f"{node}[{index}]: reused TX slot differs byte-for-byte from P1-006 oracle")
        expected_size = (77832 if node == "p1" else 20488) if index in (0, 12) else (
            38920 if node == "p1" else 10248)
        require(length == expected_size, f"{node}[{index}]: FILL/HIT packet byte count mismatch")
        local_offset += length
    return {"projection": node, "works": 24, "tx_bytes": local_offset,
            "direct_sha256": sha(direct), "template_sha256": sha(template),
            "reused_sha256": None if reused is None else sha(reused),
            "byte_for_byte_matches_p1_006_frozen_reference": True}


def verify(root: Path) -> dict:
    identity = json.loads((root / "reference-identity.json").read_text(encoding="utf-8"))
    oracle_dir = root / "oracle"
    ledger = json.loads((oracle_dir / "ledger.json").read_text(encoding="utf-8"))
    reference = (oracle_dir / "input.bin").read_bytes()
    require(sha(reference) == ledger["input_sha256"] ==
            "ccfe2b85f94f8248a55e5154ba9cef44398d4ecc7c253c47509f2848e10c5132",
            "fresh independent P1-006-derived TX reference identity mismatch")
    require(identity["p1_006_manifest_sha256"] ==
            "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde",
            "source bundle is not the frozen P1-006 16x16 manifest")
    rows = {node: verify_projection(root, node, ledger, reference) for node in ("p1", "p2")}
    require(rows["p1"]["tx_bytes"] == 1011904 and rows["p2"]["tx_bytes"] == 266432,
            "T5 OUT/FFN3 compact packet totals differ from frozen table")
    return {"status": "PASS", "source": identity, "projection_results": rows,
            "scope": "public PreparedJob direct packing and BuildPacketTemplate packing compared byte-for-byte, each work, against fresh oracle derived from hash-locked P1-006 input_packets.bin; raw HAL tx evidence is separate from board M5_READY totals"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("--result-json", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.prepared)
        rendered = json.dumps(result, indent=2, ensure_ascii=False)
        if args.result_json:
            args.result_json.parent.mkdir(parents=True, exist_ok=True)
            args.result_json.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
