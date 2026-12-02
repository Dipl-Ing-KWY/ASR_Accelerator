"""Rebuild the two real matrix baselines. Run from anywhere with Python + NumPy."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "reports/P7-001/20261201-u2-t5-byte-02"
IDENTITY = ROOT / "reports/P7-001/20261201-u2-validation-final/t5-case-06db/fixture.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, label):
    if not condition:
        raise ValueError(label)


def projection(index, k, identity, frozen, output):
    prefix = f"p{index}"
    source = identity["projections"][prefix]
    a = np.fromfile(FIXTURE / f"{prefix}.a.bin", "u1").reshape(32, k)
    b = np.fromfile(FIXTURE / f"{prefix}.b.bin", "i1").reshape(k, 192)
    za = int((FIXTURE / f"{prefix}.za.txt").read_text())
    require(digest(a) == source["a_sha256"] and digest(b) == source["b_sha256"]
            and za == source["za"], f"{prefix} input identity")

    acc = (a.astype(np.int64) - za) @ b.astype(np.int64)
    require(acc.min() >= -(2**31) and acc.max() < 2**31, "INT32 overflow")
    c = acc.astype("<i4")
    # Independent historical tile order m0, n0, r, c.
    expected = frozen[index-1].reshape(2, 12, 16, 16).transpose(0, 2, 1, 3).reshape(32, 192)
    require(np.array_equal(c, expected), f"{prefix} frozen golden mismatch")
    panel = b.reshape(k, 12, 16).transpose(1, 0, 2).copy()
    for j in range(12):
        require(np.array_equal(panel[j], b[:, 16*j:16*j+16]), "B panel address")
    for suffix, array in [("bpanel.i8", panel), ("c.i32le", c)]:
        (output / f"{prefix}.{suffix}").write_bytes(array.tobytes())
    return dict(node=["OUT", "FFN3"][index-1], m=32, n=192, k=k, za=za,
                a_sha256=digest(a), b_sha256=digest(b), panel_sha256=digest(panel),
                c_sha256=digest(c), golden_i64le_sha256=digest(acc.astype("<i8")),
                a_row_offsets=[r*k for r in range(32)],
                b_panel_offsets=[j*k*16 for j in range(12)],
                c_row_offsets=[r*192*4 for r in range(32)],
                logical_bytes=dict(a=a.nbytes, b=b.nbytes, c=c.nbytes),
                m8_vector_count=24*k, checked_outputs=c.size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    output = parser.parse_args().out
    output.mkdir(parents=True, exist_ok=True)
    identity = json.loads(IDENTITY.read_text())
    data = (FIXTURE / "oracle/golden.bin").read_bytes()
    reference = json.loads((FIXTURE / "reference-identity.json").read_text())
    require(digest(data) == reference["frozen_panel_oracle"]["golden_sha256"], "frozen C identity")
    frozen = np.frombuffer(data, "<i4").reshape(2, 24, 16, 16)
    jobs = [projection(i, k, identity, frozen, output) for i, k in [(1, 2432), (2, 640)]]
    result = dict(layout="Bpanel-v1[j,k,c]", offset_units="bytes relative to each buffer",
                  oracle_sha256=digest(Path(__file__).read_bytes()), fixture_sha256=digest(IDENTITY.read_bytes()),
                  model_sha256=identity["model_sha256"], capture_sha256=identity["capture_sha256"],
                  historical_golden_sha256=digest(data), jobs=jobs)
    (output / "baseline_manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    print("HOST: 12288 INT32 matched; 73728 logical M8 vectors")


if __name__ == "__main__":
    main()
