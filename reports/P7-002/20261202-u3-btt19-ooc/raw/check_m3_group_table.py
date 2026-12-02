import hashlib
import json
from pathlib import Path
import sys

profile = Path(sys.argv[1])
table_path = profile / "group_profile.json"
actual = json.loads(table_path.read_bytes())
manifest = json.loads((profile / "manifest.json").read_bytes())
reference = json.loads(Path("reports/P7-001/20261201-u0a-int8/raw/ledger.json").read_bytes())
assert not actual["deployable"] and not manifest["deployable"]
assert actual["contract_sha256"] == "73641b4042d0d92febca550663d44b4c79880ac2abfd0938c5276d4d1c40eb8c"
assert hashlib.sha256(table_path.read_bytes()).hexdigest() == manifest["group_profile_sha256"]
for name, sha in manifest["generated"].items():
    assert hashlib.sha256((profile / "control" / name).read_bytes()).hexdigest() == sha
assert manifest["selectors"] == [0x80000010, 0x80000011, 0x80000012, 0x80000013]
genuine = reference["works"]
for group_index, group in enumerate(actual["selectors"]):
    leaves = group["leaves"]
    rows = genuine[group_index * 12:(group_index + 1) * 12]
    assert len(leaves) == len(rows) == 12
    assert group["selector"] == 0x80000010 + group_index
    assert group["block_id"] == group_index // 2 + 1 and group["shape_id"] == 1
    assert group["first_work_id"] == 12 * (group_index % 2)
    assert group["tx_bytes"] == sum(row["tx_bytes"] for row in rows)
    assert group["rx_bytes"] == sum(row["rx_bytes"] for row in rows)
    first_job_row = genuine[(group_index // 2) * 24]
    for direction in ("tx", "rx"):
        start = rows[0][f"{direction}_offset"]
        job_start = first_job_row[f"{direction}_offset"]
        assert group[f"job_{direction}_offset_bytes"] == start - job_start
    for index, (leaf, row) in enumerate(zip(leaves, rows)):
        assert leaf["work_id"] == index + group["first_work_id"]
        actual_leaf = ("m0", "n0", "k_total", "expect_in_bytes", "expect_out_bytes")
        expected_leaf = ("m0", "n0", "k", "tx_bytes", "rx_bytes")
        assert tuple(leaf[key] for key in actual_leaf) == tuple(row[key] for key in expected_leaf)
        for direction in ("tx", "rx"):
            first = rows[0][f"{direction}_offset"]
            assert leaf[f"group_{direction}_offset_bytes"] == row[f"{direction}_offset"] - first
        assert leaf["m_valid"] == leaf["n_valid"] == 16
        assert leaf["cache_cmd"] == {"FILL": 1, "HIT": 2}[row["mode"]]
        assert leaf["job_last"] == int(group_index % 2 == 1 and index == 11)
print(json.dumps({"status": "PASS", "scope": "generated group table and binding only",
                  "groups": 4, "leaves": 48, "manifest": manifest}, indent=2))
