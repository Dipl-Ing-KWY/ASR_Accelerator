$raw=(New-Item -ItemType Directory -Path 'reports/P4-003/20261129-throughput-t4-20261128T235649Z/raw/m6-core' -Force).FullName
$stage=(New-Item -ItemType Directory -Path 'build/t4-m6-core' -Force).FullName
@'
from pathlib import Path
import hashlib
import json
r=Path("build/t4-compact-oracle-r2")
out=Path("build/t4-m6-core")
ledger=json.loads((r/"ledger.json").read_text())
tx=(r/"input.bin").read_bytes()
rx=(r/"golden.bin").read_bytes()
assert hashlib.sha256(tx).hexdigest()==ledger["input_sha256"]
assert hashlib.sha256(rx).hexdigest()==ledger["golden_sha256"]
keys=[ledger["works"][0],ledger["works"][23]]
with (out/"packet.hex").open("w") as f:
    for work in keys:
        j=work["tx_offset"]
        f.writelines(f"{b:02x}\n" for b in tx[j:j+work["tx_bytes"]])
with (out/"golden.hex").open("w") as f:
    for work in keys:
        j=work["rx_offset"]
        data=rx[j:j+work["rx_bytes"]]
        f.writelines(f"{int.from_bytes(data[i:i+4], 'little'):08x}\n" for i in range(0,len(data),4))
'@ | python -
if($LASTEXITCODE){exit $LASTEXITCODE}
$names=@('build/t4-product-final/generated/p1006_reference_constants.sv','build/t4-product-final/control/m6_control_params_pkg.sv',
        'pl/rtl/integration/navigator_projection_core.sv','pl/tb/integration/tb_t4_projection_m6.sv')
foreach($dir in 'control','dataflow','compute'){
  $names+=@(Get-ChildItem "pl/rtl/$dir" -Filter '*.sv' | ForEach-Object FullName)
}
$files=@($names | Resolve-Path | ForEach-Object Path)
$exec=@{cwd=$stage;rtl_source='8d4454f262719c0b3d2c1a44793064d6aff89480';source_sha256=@(Get-FileHash -LiteralPath $files);
        fixture_sha256=@(Get-FileHash "$stage/packet.hex","$stage/golden.hex");exit=@{}}
$exec.commands=@(@('xvlog','-sv')+$files,@('xelab','tb_t4_projection_m6','-s','t4_m6','-timescale','1ns/1ps'),
         @('xsim','t4_m6','--runall','--testplusarg','packet=packet.hex','--testplusarg','gold=golden.hex'))
Push-Location $stage
try {
  xvlog -sv @files *> "$raw/xvlog.log"
  $exec.exit.compile=$LASTEXITCODE
  if($LASTEXITCODE){exit $LASTEXITCODE}
  xelab tb_t4_projection_m6 -s t4_m6 -timescale 1ns/1ps *> "$raw/xelab.log"
  $exec.exit.elab=$LASTEXITCODE
  if($LASTEXITCODE){exit $LASTEXITCODE}
  xsim --% t4_m6 --runall --testplusarg "packet=packet.hex" --testplusarg "gold=golden.hex" > xsim.log 2>&1
  $exec.exit.sim=$LASTEXITCODE
  Copy-Item -LiteralPath xsim.log "$raw/xsim.log"
  Get-Content "$raw/xsim.log" -Tail 9
  if($LASTEXITCODE){exit $LASTEXITCODE}
  if(-not (Select-String '^PASS T4 M6 selection/length' -Path "$raw/xsim.log")){throw 'missing T4 M6 completion'}
} finally {
  $exec | ConvertTo-Json -Depth 9 | Set-Content "$raw/execution.json" -Encoding utf8
  Pop-Location
}
