#!/usr/bin/env python3
"""Package the verified P8-S04 user-space application without SD boot files."""

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile


ROOT = Path(__file__).resolve().parents[2]
BUNDLE = "asr-lab-v1"
STAGE = "build/board/p8-s04-maintenance/"
INPUTS = {
    "acm-modules.tgz": (STAGE + "acm-modules.tgz",
                        "b07e1a06f73fc4f2bce19b2ffb5a2c3f280b15d23f22cb0c5487045b8eb2fa6c"),
    "usb-maintenance.dts": ("ps/driver/dts/navigator-usb-maintenance-overlay.dts",
                            "ad85238f9fd8c45cf9fd83eae83ab26e0acf66318eabd6e8cda2ce8ec184fdb7"),
    "board-audio.tgz": ("build/board/p8-s04-console-r1/board.tgz",
                        "546672fbfc55cff257aab8d562e12da1a12057687fb7dc26f251721054bb46ba"),
    "helpers.tgz": (STAGE + "helpers.tgz",
                    "114237c0f626f2afe3fc7f5ecac9881492a9db55ad705e0023280ec5ae499443"),
    "handoff.sh": (STAGE + "handoff.sh",
                   "5b292ce6ed78a1344378d8870ae9ab589741185fe6156ac001b3fd1fee847895"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def archive_bytes(entries):
    target = io.BytesIO()
    with gzip.GzipFile(fileobj=target, mode="wb", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w|") as bundle:
            for name, data in entries.items():
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                bundle.addfile(entry, io.BytesIO(data))
    return target.getvalue()


def archive_entries(payload):
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as bundle:
        return {entry.name: bundle.extractfile(entry).read() for entry in bundle if entry.isfile()}


def arm_program(path):
    program = path.read_bytes()
    if program[:7] != b"\x7fELF\x01\x01\x01" or program[18:20] != b"\x28\x00":
        raise ValueError(f"expected a 32-bit ARM ELF: {path}")
    return program


def checksums(entries):
    return "".join(f"{digest(data)}  {name}\n" for name, data in entries.items()).encode("ascii")


def assets(arm_build):
    entries = {}
    for name, (source, expected) in INPUTS.items():
        payload = (ROOT / source).read_bytes()
        if digest(payload) != expected:
            if name != "usb-maintenance.dts" or digest(payload.replace(b"\n", b"\r\n")) != expected:
                raise ValueError(f"asset differs from verified board bundle: {source}")
        entries[name] = payload
    audio = archive_entries(entries["board-audio.tgz"])
    del audio["SHA256SUMS"]
    for name in ("asr-sherpa-hybrid", "mic-live-stream"):
        audio[name] = arm_program(arm_build / name)
    audio["SHA256SUMS"] = checksums(audio)
    entries["board-audio.tgz"] = archive_bytes(audio)

    helpers = archive_entries(entries["helpers.tgz"])
    config_name = "serial_navigator_finite_pty.json"
    config = json.loads(helpers[config_name])
    base = "/tmp/p8_navigator_warm"
    config.update(helper_path=f"{base}/run_navigator_serial_helper.sh",
                  helper_args=[base, f"{base}/runs"], diagnostics_path=f"{base}/helper.stderr")
    helpers[config_name] = (json.dumps(config, indent=2) + "\n").encode("ascii")
    for name in ("run_navigator_console_capture.sh", "run_navigator_serial_helper.sh"):
        helpers[name] = (ROOT / "tests/end_to_end/serial_app" / name).read_bytes().replace(b"\r\n", b"\n")
    entries["helpers.tgz"] = archive_bytes(helpers)
    entries["serial-app.tgz"] = archive_bytes({"serial_app": arm_program(arm_build / "serial_app")})
    entries["handoff.sh"] = entries["handoff.sh"].replace(
        b"base=/tmp/p8_navigator_finite\n", f"base={base}\n".encode("ascii"), 1)
    entries["navigator_serial_lab.sh"] = (ROOT / "scripts/build/navigator_serial_lab.sh").read_bytes().replace(b"\r\n", b"\n")
    entries["SHA256SUMS"] = checksums(entries)
    return entries


def package(output, arm_build):
    entries = assets(arm_build)
    output.mkdir()
    directory = output / BUNDLE
    directory.mkdir()
    for name, data in entries.items():
        (directory / name).write_bytes(data)
    archive = output / f"{BUNDLE}.tgz"
    archive.write_bytes(archive_bytes({f"{BUNDLE}/{name}": data for name, data in entries.items()}))
    print(f"{digest(archive.read_bytes())}  {archive}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--arm-build", type=Path, required=True,
                        help="directory containing freshly built ARM32 runtime, mic adapter and serial app")
    args = parser.parse_args()
    package(args.output, args.arm_build)


if __name__ == "__main__":
    main()
