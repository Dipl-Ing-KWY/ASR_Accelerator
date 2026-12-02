"""Run from the repository root at 75e7c64 or later. Requires Python and NumPy."""
from pathlib import Path
import hashlib
import numpy as np

source = Path("reports/P7-001/20261201-u2-t5-byte-02")
out = Path("build/v06-raw-loader")
out.mkdir(parents=True, exist_ok=True)
oracle = (source / "oracle/golden.bin").read_bytes()
assert hashlib.sha256(oracle).hexdigest() == "ccee74d3d9602aa19ad8ab93e8d9a5aae26aa00b1383a71a09da26738a6db487"
tiles = np.frombuffer(oracle, "<i4").reshape(2, 2, 12, 16, 16)
for node, k in [(1, 2432), (2, 640)]:
    a = np.fromfile(source / f"p{node}.a.bin", "u1").reshape(32, k)
    b = np.fromfile(source / f"p{node}.b.bin", "i1").reshape(k, 192)
    za = int((source / f"p{node}.za.txt").read_text())
    c = (a.astype("i8") - za) @ b.astype("i8")
    np.testing.assert_array_equal(c, tiles[node-1].transpose(0, 2, 1, 3).reshape(32, 192))
    panels = b.reshape(k, 12, 16).transpose(1, 0, 2).copy()
    for kind, blob, dtype in [("a", a, "<u8"), ("b", panels, "<u8"), ("c", c.astype("<i4"), "<u4")]:
        words = np.frombuffer(blob.tobytes(), dtype)
        path = out / f"p{node}.{kind}.hex"
        with path.open("w", encoding="ascii", newline="\n") as stream:
            np.savetxt(stream, words, fmt="%08x" if kind == "c" else "%016x")
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path)
