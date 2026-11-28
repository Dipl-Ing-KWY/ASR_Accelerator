"""Package the PS-only workbench update for an existing Navigator TTS kit."""

import argparse
import gzip
import hashlib
import io
import tarfile
from pathlib import Path


LAUNCHER = Path(__file__).with_name("navigator_tts_serial_lab.sh")
MANIFEST = "VOICE_SERIAL_SHA256SUMS"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def package(base, executable, output):
    updates = {
        "navigator_tts_serial": executable.read_bytes(),
        LAUNCHER.name: LAUNCHER.read_bytes().replace(b"\r\n", b"\n"),
    }
    with tarfile.open(base) as archive:
        source = {item.name.removeprefix("./"): item for item in archive if item.isfile()}
        if not {*updates, MANIFEST} <= source.keys():
            raise ValueError("The base archive is missing the serial launcher or manifest")
        with archive.extractfile(source[MANIFEST]) as raw_manifest:
            lines = raw_manifest.read().decode("ascii").splitlines()
        names = [row.split(maxsplit=1)[1].lstrip("*") for row in lines]
        if len(set(names)) != len(names) or not updates.keys() <= set(names):
            raise ValueError("Unexpected base manifest entries")
        for entry, name in zip(lines, names):
            with archive.extractfile(source[name]) as file:
                if digest(file.read()) != entry.split()[0]:
                    raise ValueError(f"Base archive checksum mismatch: {name}")
        updates[MANIFEST] = "".join(
            f"{digest(updates[name])}  {name}\n" if name in updates else f"{line}\n"
            for line, name in zip(lines, names)
        ).encode("ascii")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as compressed, gzip.GzipFile(fileobj=compressed, filename="", mode="wb", mtime=0) as gzip_stream, \
            tarfile.open(fileobj=gzip_stream, mode="w") as archive:
        for name, payload in updates.items():
            entry = tarfile.TarInfo(name)
            entry.mode = 0o644 if name == MANIFEST else 0o755
            entry.size = len(payload)
            archive.addfile(entry, io.BytesIO(payload))
    print(f"{digest(output.read_bytes())}  {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--executable", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    package(args.base, args.executable, args.output)


if __name__ == "__main__":
    main()
