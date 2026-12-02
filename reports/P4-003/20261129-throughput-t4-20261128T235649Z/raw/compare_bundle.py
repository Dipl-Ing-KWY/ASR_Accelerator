"""Compare the T4 production bundle with the separately generated frozen oracle."""
import argparse
import hashlib
import json
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(bundle, oracle):
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert manifest["layout_version"] == 3 and manifest["deployable"] is False
    for name, entry in manifest["generated_files"].items():
        contents = (bundle / name).read_bytes()
        assert (len(contents), digest(contents)) == (entry["bytes"], entry["sha256"]), name
    reference = json.loads((oracle / "ledger.json").read_text())
    expected_input = (oracle / "input.bin").read_bytes()
    expected_output = (oracle / "golden.bin").read_bytes()
    assert digest(expected_input) == reference["input_sha256"]
    assert digest(expected_output) == reference["golden_sha256"]
    assert digest((bundle / "work_table.json").read_bytes()) == manifest["work_table_sha256"]
    table = json.loads((bundle / "work_table.json").read_text())
    profile = json.loads((bundle / "control_profile.json").read_text())
    assert (profile["constants"]["BUILD_ID"],profile["constants"]["CONFIG_ID"]) == (0xF6000014,0xF6000314)
    assert profile["works"] == table
    assert len(table) == len(reference["works"]) == 24
    for index, key in enumerate(("p1", "p2")):
        folder = bundle / key
        tx = (folder / "input_packets.bin").read_bytes()
        rx = (folder / "output_packets.bin").read_bytes()
        works = json.loads((folder / "schedule.json").read_text())["works"]
        for work, expected, row in zip(works, reference["works"][index * 12:(index + 1) * 12],
                                       table[index * 12:(index + 1) * 12], strict=True):
            assert (work["m0"],work["n0"],work["input_bytes"],work["output_bytes"]) == (
                expected["m0"],expected["n0"],expected["tx_bytes"],expected["rx_bytes"])
            assert row["expect_in_bytes"] == expected["tx_bytes"] and row["expect_out_bytes"] == expected["rx_bytes"]
            index_in = work["tx_slot_offset"]
            end_in = index_in + work["input_bytes"]
            ref_in = expected["tx_offset"]
            assert tx[index_in:end_in] == expected_input[ref_in:ref_in + work["input_bytes"]]
            assert not any(tx[end_in:index_in + work["tx_slot_bytes"]])
            index_out = work["work_id"] * 2048
            ref_out = expected["rx_offset"]
            assert rx[index_out:index_out + 2048] == expected_output[ref_out:ref_out + 2048]
    print("PASS T4 all 24 production packets, ordered INT32 output, table and manifest match")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--oracle", required=True, type=Path)
    args = parser.parse_args()
    check(args.bundle, args.oracle)
