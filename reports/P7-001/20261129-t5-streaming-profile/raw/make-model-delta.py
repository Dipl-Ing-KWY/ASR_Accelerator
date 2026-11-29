"""Pack the known ONNX rewrite relative to the exact original stored on SD."""
import argparse
import hashlib
from pathlib import Path
import struct

ORIGINAL = "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"
HYBRID = "82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6"
LITERAL = 0xFFFFFFFF


def sha(data):
    return hashlib.sha256(data).hexdigest()


def common(source, target, x, y):
    lo, hi = 0, min(len(source) - x, len(target) - y)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if source[x:x + mid] == target[y:y + mid]:
            lo = mid
        else:
            hi = mid - 1
    return lo


def make_delta(source, target):
    chunks = []
    x = y = 0
    while y < len(target):
        n = common(source, target, x, y)
        if n:
            chunks.append((x, n, b""))
            x += n
            y += n
            continue
        best = None
        for skip in range(min(4096, len(target) - y - 63)):
            if best is not None and skip >= best[0]:
                break
            anchor = target[y + skip:y + skip + 64]
            match = source.find(anchor, x, x + 4096 + 64)
            if match >= 0:
                key = (match - x + skip, match, skip)
                if best is None or key < best:
                    best = key
        n = len(target) - y if best is None else best[2]
        if n:
            chunks.append((LITERAL, n, target[y:y + n]))
            y += n
        if best is not None:
            x = best[1]
    replay = b"".join(data if off == LITERAL else source[off:off + size]
                      for off, size, data in chunks)
    if replay != target:
        raise ValueError("patch verification failed")
    return (struct.pack("<II", len(target), len(chunks)) +
            b"".join(struct.pack("<II", off, n) + data for off, n, data in chunks))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "hybrid", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    source, target = args.original.read_bytes(), args.hybrid.read_bytes()
    if sha(source) != ORIGINAL or sha(target) != HYBRID:
        raise ValueError("unexpected frozen ONNX identity")
    patch = make_delta(source, target)
    if len(patch) > 131072:
        raise ValueError("frozen model rewrite exceeded the delta budget")
    args.out.write_bytes(patch)
    print(f"source={ORIGINAL} hybrid={HYBRID} delta={sha(patch)} delta_bytes={len(patch)}")


if __name__ == "__main__":
    main()
