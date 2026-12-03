"""Check W0 clock-init provenance in XSA, linked FSBL and Zynq BOOT.BIN."""
import argparse
import hashlib
import re
import struct
import zipfile
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kind", choices=("xsa", "elf", "boot"))
parser.add_argument("file", type=Path)
args = parser.parse_args()
blob = args.file.read_bytes()
offset = 0
if args.kind == "xsa":
    with zipfile.ZipFile(args.file) as z:
        names = [n for n in z.namelist() if n.split("/")[-1] == "ps7_init.c"]
        if len(names) != 1:
            raise SystemExit("expected one ps7_init.c")
        src = z.read(names[0]).decode()
    src = re.sub(r"/\*.*?\*/|//[^\n]*", "", src, flags=re.S)
    values = [(int(m,16), int(v,16)) for m,v in re.findall(
        r"EMIT_MASKWRITE\(\s*0xF8000170U?\s*,\s*0x([0-9a-f]+)U?\s*,\s*0x([0-9a-f]+)U?\s*\)",
        src, re.I)]
else:
    if args.kind == "boot":
        if len(blob)<0x38 or blob[0x24:0x28] != b"XNLX":
            raise SystemExit("invalid Zynq boot header")
        offset, length = struct.unpack_from("<II", blob, 0x30)
        if offset < 0x38 or not length or offset+length > len(blob):
            raise SystemExit("invalid FSBL bounds")
        blob = blob[offset:offset+length]
    elif blob[:6] != b"\x7fELF\x01\x01" or blob[18:20] != b"\x28\0":
        raise SystemExit("expected little-endian ARM32 ELF")
    prefix = struct.pack("<II", 0x33, 0xf8000170)
    positions = [m.start() for m in re.finditer(re.escape(prefix), blob) if not m.start()%4]
    values = [struct.unpack_from("<II",blob,p+8) for p in positions]
    print("table offsets", [hex(offset+p) for p in positions])
if values != [(0x03f03f30,0x00300600)]*3:
    raise SystemExit(f"unexpected PS7 FCLK0 init entries {values}")
print("PASS three pinned 6x3 IO-PLL init entries",args.kind,hashlib.sha256(args.file.read_bytes()).hexdigest())
