#!/usr/bin/env python3
"""Fetch and verify the pinned sherpa-onnx LinearResample dependency."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path


MANIFEST_RELATIVE = Path("third_party/sherpa_resample_manifest.json")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_file(root: Path, item: dict) -> tuple[bool, str]:
    path = root / item["path"]
    if not path.is_file():
        return False, "missing"
    actual = sha256(path)
    if actual != item["sha256"]:
        return False, "sha256 mismatch: " + actual
    return True, actual


def fetch_file(root: Path, item: dict) -> None:
    target = root / item["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        ok, detail = verify_file(root, item)
        if not ok:
            raise RuntimeError(
                "Refusing to overwrite existing dependency file "
                f"{target}: {detail}"
            )
        print(f"verified {item['sha256']}  {item['path']}")
        return

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=target.name + ".", suffix=".download",
            dir=target.parent, delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            request = urllib.request.Request(
                item["url"], headers={"User-Agent": "ASR-Accelerator-build"}
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    temporary.write(chunk)

        actual = sha256(temporary_path)
        if actual != item["sha256"]:
            raise RuntimeError(
                f"SHA-256 mismatch for {item['path']}: expected "
                f"{item['sha256']}, got {actual}"
            )
        os.replace(temporary_path, target)
        temporary_path = None
        print(f"downloaded {actual}  {item['path']}")
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true",
        help="verify local files without downloading missing sources",
    )
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[2]
    manifest_path = root / MANIFEST_RELATIVE
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest["source_files"]
        license_item = manifest["license"]
        items = list(files) + [
            {
                "path": license_item["path"],
                "url": (
                    "https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/"
                    + manifest["revision"] + "/LICENSE"
                ),
                "sha256": license_item["sha256"],
            }
        ]

        for item in items:
            ok, detail = verify_file(root, item)
            if ok:
                print(f"verified {detail}  {item['path']}")
            elif args.check:
                print(
                    "BLOCKED: " + item["path"] + " is " + detail
                    + "; run `python scripts/build/fetch_sherpa_resample.py`",
                    file=sys.stderr,
                )
                return 2
            else:
                fetch_file(root, item)

        return 0
    except (OSError, KeyError, ValueError, urllib.error.URLError,
            RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
