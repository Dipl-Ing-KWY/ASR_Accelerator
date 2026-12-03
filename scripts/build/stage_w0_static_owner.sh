#!/usr/bin/env bash
# Prepare a NEW source directory for a disposable maintenance kernel build.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
out=$1
mkdir "$out"
cp "$root"/ps/driver/{asr_matrix_w0_probe.c,asr_matrix_w0_review.h,asr_matrix_submit_v1.h} "$out/"
cp "$root"/ps/driver/asr_w0_clock{,_linux}.h "$out/"
mkdir "$out/include"
cp "$root/ps/include/asr_matrix_job_v1.h" "$out/include/"
sed -i 's|"../include/|"include/|' "$out/asr_matrix_submit_v1.h"
python3 - "$out/asr_matrix_w0_probe.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
for old,new in [
    ('.driver = { .name', '.driver = { .suppress_bind_attrs = true, .name'),
    ('module_platform_driver(asr_w0_driver);',
     '#if defined(MODULE) || IS_ENABLED(CONFIG_OF_OVERLAY) || IS_ENABLED(CONFIG_FPGA_MGR_ZYNQ_FPGA)\n'
     '#error "Requires static maintenance DT and bootloader-configured PL"\n'
     '#endif\nbuiltin_platform_driver(asr_w0_driver);')]:
    if s.count(old)!=1: sys.exit('unexpected probe source')
    s=s.replace(old,new)
p.write_text(s)
PY
printf '%s\n' 'obj-y := asr_matrix_w0_probe.o' > "$out/Makefile"
