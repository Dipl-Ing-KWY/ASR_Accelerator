#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
python3 - "$t" <<'PY'
import struct, sys, zipfile
from pathlib import Path
p=Path(sys.argv[1])
for name,value in [('correct',0x00300600),('old',0x00600600)]:
    w=struct.pack('<IIII',0x33,0xf8000170,0x03f03f30,value)
    body=w*3
    header=bytearray(0x100)
    header[0x24:0x28]=b'XNLX'
    struct.pack_into('<II',header,0x30,len(header),len(body))
    (p/(name+'.boot')).write_bytes(header+body+w.replace(struct.pack('<I',value),struct.pack('<I',0x00300600))*3)
    elf=bytearray(64); elf[:6]=b'\x7fELF\x01\x01'; elf[18]=40
    (p/(name+'.elf')).write_bytes(elf+body)
    with zipfile.ZipFile(p/(name+'.xsa'),'w') as z:
        z.writestr('ps7_init.c', f'EMIT_MASKWRITE(0XF8000170, 0x03F03F30U, 0x{value:08X}U),\n'*3)
PY
for kind in xsa elf boot; do
    python3 scripts/verification/check_w0_fsbl_clock.py "$kind" "$t/correct.$kind"
    if python3 scripts/verification/check_w0_fsbl_clock.py "$kind" "$t/old.$kind"; then exit 1; fi
done
cat > "$t/od" <<'MOCK'
#!/bin/sh
printf '1 252 160 85\n'
MOCK
cat > "$t/devmem" <<'MOCK'
#!/bin/sh
[ "$#" = 2 ] && [ "$2" = 32 ] || exit 1
case "$1" in
0xF8000170) echo "$CTRL";; 0xF8000178) echo "$GATE";;
0xF800010C) echo 0x0000003f;; 0xF8000108) echo 0x00036000;; *) exit 1;; esac
MOCK
chmod +x "$t/od" "$t/devmem"
export PATH="$t:$PATH" GATE=0x00000000
check=tests/dma/board/check_navigator_t5_fclk100.sh
export CTRL=0x00300600
sh "$check" --w0-clock-only
export CTRL=0x00101200
if sh "$check" --w0-clock-only; then exit 1; fi
export CTRL=0x00600600
if sh "$check" --w0-clock-only; then exit 1; fi
export CTRL=0x00300600 GATE=0x00000001
if sh "$check" --w0-clock-only; then exit 1; fi
echo 'HOST: source/ELF/bounded BOOT and live-check entry rejected wrong inputs'
