#!/usr/bin/env python3
"""Generate the U3-only M5 diagnostic from one pinned reviewed source revision."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess

BASE_SHA256 = "dbb8b56bacb898a7528e2484522959466fb1359440f22e77c1de3beac459f93c"

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--patch", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    raw = a.base.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != BASE_SHA256:
        raise SystemExit(f"unexpected M5 safety source revision: {digest}")
    if a.out.exists():
        raise SystemExit(f"output already exists: {a.out}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    text = raw.decode("utf-8").replace("\r\n", "\n")
    a.out.write_text(text, encoding="utf-8", newline="\n")
    patch = shutil.which("patch")
    if not patch:
        a.out.unlink(missing_ok=True)
        raise SystemExit("patch utility not found")
    result = subprocess.run([patch, "--batch", "--forward", "-p0", "-i", str(a.patch.resolve())],
                            cwd=a.out.parent, text=True, capture_output=True, check=False)
    if result.returncode:
        raise SystemExit(result.stdout + result.stderr)
    a.out.with_name(a.out.name + ".orig").unlink(missing_ok=True)
    generated = a.out.read_bytes()
    if (b"#ifdef ASR_U3_BTT17" not in generated or
            b"JOB_GEN value=%08x%08x" not in generated or
            b"GROUP_COMPLETE epoch=%u" not in generated):
        raise SystemExit("generated source is missing the scoped U3 path or generation readback")
    print(f"base_sha256={digest}")
    print(f"patch_sha256={hashlib.sha256(a.patch.read_bytes()).hexdigest()}")
    print(f"generated_sha256={hashlib.sha256(generated).hexdigest()}")

if __name__ == "__main__":
    main()
