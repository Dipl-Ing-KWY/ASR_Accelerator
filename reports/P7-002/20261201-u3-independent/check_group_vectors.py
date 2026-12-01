#!/usr/bin/env python3
"""Reconcile U3 BTT17 TX against frozen U0a oracle and archived T5 package."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

CAPTURE_SHA256 = "fe479ea21b88e16ebbf665dc101e4892a6f6e9c790ccb666e744d8013cf438a3"
CANDIDATE_MANIFEST_SHA256 = "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde"
P1_INPUT_SHA256 = "add1f6551ce19f1c0efb12319788a31a24447f2f4dd4f4dd05e4e0bd1aa4d8c0"
P1_OUTPUT_SHA256 = "394070a7485c727f6b007d8bd5ceb6f909238a8f0a91e9e4e9598694eb8b1fa0"
T5_MANIFEST_SHA256 = "e7867aadeefe61af95fc46571c69d587199f6db37bb298c80e98cc0923eb0ab2"
U0A_FULL_TX_SHA256 = "ccfe2b85f94f8248a55e5154ba9cef44398d4ecc7c253c47509f2848e10c5132"
U0A_FULL_RX_SHA256 = "ccee74d3d9602aa19ad8ab93e8d9a5aae26aa00b1383a71a09da26738a6db487"
GROUP_TX_SHA256 = "d5362861068ba0fb58f0a7aba6c35f211b2e3bdec3ce0a61a236cc0e65155fe2"
GROUP_RX_SHA256 = "8e000284d7a93358c227ed0f6ee609fedbd22a50e623ef81f24fc8baa697ec1f"
EXPECTED_ROWS = [
    {"node":"p1", "generation":1, "m0":0, "n0":0, "k":2432, "mode":"FILL",
     "tx_offset":0, "tx_bytes":77832, "rx_offset":0, "rx_bytes":1024},
    {"node":"p1", "generation":1, "m0":0, "n0":16, "k":2432, "mode":"HIT",
     "tx_offset":77832, "tx_bytes":38920, "rx_offset":1024, "rx_bytes":1024},
]

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", type=Path, required=True, help="ASR_Accelerator artifact root")
    ap.add_argument("--u0a-report", type=Path, required=True, help="frozen U0a report directory")
    ap.add_argument("--u0a-oracle-vectors", type=Path, required=True, help="U0a oracle output directory with input.bin/golden.bin/ledger.json")
    ap.add_argument("--u3-report", type=Path, required=True, help="U3 trial report containing raw/group-ledger.json")
    ap.add_argument("--t5-bundle", type=Path, required=True, help="archived final T5 package root")
    ap.add_argument("--out", type=Path, required=True, help="evidence JSON output path")
    a = ap.parse_args()
    bundle = a.project / "build/tests/navigator-16x16-candidate"
    ledger_path = a.u0a_report / "raw/ledger.json"
    assets_path = a.u0a_report / "raw/assets.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    assets = json.loads(assets_path.read_text(encoding="utf-8"))
    rows = ledger["works"][:2]
    actual_rows = [{k: row[k] for k in EXPECTED_ROWS[i]} for i, row in enumerate(rows)]
    assert actual_rows == EXPECTED_ROWS, actual_rows
    assert ledger["tx_bytes"] == 1_278_336 and ledger["rx_bytes"] == 49_152
    assert ledger["input_sha256"] == U0A_FULL_TX_SHA256
    assert ledger["golden_sha256"] == U0A_FULL_RX_SHA256
    u3_group_ledger_path = a.u3_report / "raw/group-ledger.json"
    u3_groups = json.loads(u3_group_ledger_path.read_text(encoding="utf-8"))
    u3_trial = u3_groups["trial_btt17"]
    assert (u3_trial["node"], u3_trial["m0"], u3_trial["works"], u3_trial["tx_bytes"], u3_trial["rx_bytes"]) == ("p1", 0, 2, 116752, 2048)
    assert u3_trial["tx_sha256"] == GROUP_TX_SHA256 and u3_trial["rx_sha256"] == GROUP_RX_SHA256
    asset_hash_values = [x["Hash"].lower() for x in assets]
    assert CAPTURE_SHA256 in asset_hash_values
    assert CANDIDATE_MANIFEST_SHA256 in asset_hash_values
    assert T5_MANIFEST_SHA256 in asset_hash_values
    assert sha((bundle / "capture.npz").read_bytes()) == CAPTURE_SHA256
    assert sha((bundle / "manifest.json").read_bytes()) == CANDIDATE_MANIFEST_SHA256
    candidate_manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    p1_meta = next(x for x in candidate_manifest["blocks"] if x["name"] == "p1")
    p1 = bundle / "p1"
    candidate_schedule = json.loads((p1 / "schedule.json").read_text(encoding="utf-8"))
    source_tx = (p1 / "input_packets.bin").read_bytes()
    source_rx = (p1 / "output_packets.bin").read_bytes()
    assert sha(source_tx) == P1_INPUT_SHA256 == p1_meta["input_packets_sha256"]
    assert sha(source_rx) == P1_OUTPUT_SHA256 == p1_meta["output_packets_sha256"]
    works = candidate_schedule["works"][:2]
    assert [(w["work_id"],w["m0"],w["n0"],w["input_bytes"],w["output_bytes"]) for w in works] == [
        (0,0,0,77832,1024), (1,0,16,77832,1024)]
    fill_start, hit_start = works[0]["tx_slot_offset"], works[1]["tx_slot_offset"]
    fill = source_tx[fill_start:fill_start + 77832]
    original_hit = source_tx[hit_start:hit_start + 77832]
    assert len(fill) == len(original_hit) == 77832
    assert fill[:8] == original_hit[:8] and fill[0] == 114
    k = 2432
    a_panel = np.concatenate([
        np.frombuffer(fill[pos:pos+1024], dtype=np.uint8).reshape(16,64)
        for pos in range(8, 8 + 32*k, 2048)
    ], axis=1).astype(np.int64)
    assert a_panel.shape == (16,k)
    fill_b = np.concatenate([
        np.frombuffer(fill[pos+1024:pos+2048], dtype=np.int8).reshape(64,16)
        for pos in range(8, 8 + 32*k, 2048)
    ], axis=0).astype(np.int64)
    hit_b = np.concatenate([
        np.frombuffer(original_hit[pos+1024:pos+2048], dtype=np.int8).reshape(64,16)
        for pos in range(8, 8 + 32*k, 2048)
    ], axis=0).astype(np.int64)
    assert fill_b.shape == hit_b.shape == (k,16)
    # Source T0a work slots interleave A/B per K chunk; HIT packs all B sub-slices in order.
    b_payload = b"".join(original_hit[pos+1024:pos+2048] for pos in range(8, 8 + 32*k, 2048))
    hit = original_hit[:8] + b_payload
    group_tx = fill + hit
    group_rx = source_rx[:2048]
    assert len(fill) == 77_832 and len(hit) == 38_920
    assert len(group_tx) == 116_752 and len(group_rx) == 2_048
    assert sha(group_tx) == GROUP_TX_SHA256
    assert sha(group_rx) == GROUP_RX_SHA256
    wrong_hit = original_hit[:8] + original_hit[8 + 16*k:]
    wrong_group_tx = fill + wrong_hit
    oracle_tx = (a.u0a_oracle_vectors / "input.bin").read_bytes()
    wrong_diffs = [i for i, (x, y) in enumerate(zip(wrong_group_tx, oracle_tx[:116752])) if x != y]
    assert len(wrong_diffs) == 37258 and wrong_diffs[0] == 77840
    assert sha(wrong_group_tx) == "49ac2251c412d5eb6e1a3edf19f7bc07a1f2672fbbbc12afe0e60ff1dd802a35"
    za = int(fill[0])
    calculated = b"".join(((a_panel - za) @ b).astype("<i4").tobytes() for b in (fill_b, hit_b))
    assert calculated == group_rx, "independent INT64 tile golden mismatch"
    # Rebind exact bytes to the U0a oracle's full payload and its derived first-group slice.
    oracle_rx = (a.u0a_oracle_vectors / "golden.bin").read_bytes()
    oracle_ledger = json.loads((a.u0a_oracle_vectors / "ledger.json").read_text(encoding="utf-8"))
    assert sha(oracle_tx) == U0A_FULL_TX_SHA256 == oracle_ledger["input_sha256"]
    assert sha(oracle_rx) == U0A_FULL_RX_SHA256 == oracle_ledger["golden_sha256"]
    assert group_tx == oracle_tx[:116752]
    assert group_rx == oracle_rx[:2048]
    # Rebind again to the archived final T5 work slots; T5 package slots are already transformed.
    archived_manifest = a.t5_bundle / "manifest.json"
    assert sha(archived_manifest.read_bytes()) == T5_MANIFEST_SHA256
    archived_p1 = a.t5_bundle / "p1"
    archived_schedule = json.loads((archived_p1 / "schedule.json").read_text(encoding="utf-8"))
    archived_tx = (archived_p1 / "input_packets.bin").read_bytes()
    archived_rx = (archived_p1 / "output_packets.bin").read_bytes()
    archived_works = archived_schedule["works"][:2]
    assert [(w["m0"],w["n0"],w["input_bytes"],w["output_bytes"]) for w in archived_works] == [
        (0,0,77832,1024), (0,16,38920,1024)]
    archived_packets = b"".join(archived_tx[w["tx_slot_offset"]:w["tx_slot_offset"]+w["input_bytes"]] for w in archived_works)
    assert archived_packets == group_tx
    assert archived_rx[:2048] == group_rx
    result = {
        "status":"PASS",
        "basis":{"U0a_evidence_commit":"eca2d541ac4000d17446f376fb783284a466b935",
                 "U3_snapshot_copy_commit":"7dd9a1962bb4fa17a18fc8a40577f2e2b48c2519",
                 "U0a_ledger_sha256":sha(ledger_path.read_bytes()), "U3_group_ledger_sha256":sha(u3_group_ledger_path.read_bytes()), "U0a_capture_sha256":CAPTURE_SHA256,
                 "candidate_manifest_sha256":CANDIDATE_MANIFEST_SHA256,
                 "candidate_p1_original_input_sha256":P1_INPUT_SHA256,
                 "candidate_p1_golden_sha256":P1_OUTPUT_SHA256,
                 "archived_final_T5_manifest_sha256":T5_MANIFEST_SHA256,
                 "U0a_full_input_sha256":sha(oracle_tx), "U0a_full_golden_sha256":sha(oracle_rx)},
        "group":{"node":"p1","generation":1,"m0":0,"n0s":[0,16],"k":2432,
                 "m_valid":16,"n_valid_each":16,"Za":za,"mode_sequence":["FILL","HIT"],
                 "tx_bytes":len(group_tx),"rx_bytes":len(group_rx),"tx_sha256":sha(group_tx),
                 "rx_golden_sha256":sha(group_rx),"leaf_tx_bytes":[77832,38920],
                 "leaf_rx_bytes":[1024,1024],"match_u0a_oracle_prefix":True,
                 "match_archived_T5_work_slots":True,"match_U3_fixture_hashes":True,"independent_int64_bytewise_golden":"PASS"},
        "superseded_mismatch":{"incorrect_contiguous_suffix_sha256":sha(wrong_group_tx),"first_differing_group_byte":wrong_diffs[0],"byte_wrong":wrong_group_tx[wrong_diffs[0]],"byte_correct":oracle_tx[wrong_diffs[0]],"mismatched_bytes":len(wrong_diffs)},
        "limits":["host vector reconciliation only; no RTL simulation, DMA provider, physical IRQ, board, or recovery claim"]
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
