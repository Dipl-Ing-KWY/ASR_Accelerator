param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]+$')][string]$RunId,
    [string]$OracleVectorDir = 'D:\Github_Project\ASR_Accelerator-int8-util-20261201\build\u0a-int8-oracle'
)
$ErrorActionPreference = 'Stop'
$repo = (Get-Location).Path
$out = "build/u3-arm32-btt17-$RunId"
$evidence = "reports/P7-002/20261201-u3-int8/raw/arm32-btt17-$RunId"
$vm = 'D:/Github_Project/ASR_Accelerator/build/board/navigator_linux_vm'
$remote = 'ubuntu@127.0.0.1'
$guest = "/home/ubuntu/p3-002-work/u3-btt17-$RunId"
$sshArgs = @('-p','22422','-i',"$vm/guest_ssh",'-o',"UserKnownHostsFile=$vm/known_hosts",'-o','StrictHostKeyChecking=yes','-o','BatchMode=yes','-o','ConnectTimeout=8')
$scpArgs = @('-P','22422','-i',"$vm/guest_ssh",'-o',"UserKnownHostsFile=$vm/known_hosts",'-o','StrictHostKeyChecking=yes','-o','BatchMode=yes','-o','ConnectTimeout=8')
if (Test-Path -LiteralPath $out) { throw "Output already exists: $out" }
if (Test-Path -LiteralPath $evidence) { throw "Evidence directory already exists: $evidence" }
New-Item -ItemType Directory -Path $out | Out-Null
New-Item -ItemType Directory -Path $evidence | Out-Null
$vectors = Join-Path $out 'vectors'
python scripts/model_preparation/package_u3_btt17_diag_vectors.py --oracle-dir $OracleVectorDir --out $vectors *>&1 |
    Tee-Object -FilePath (Join-Path $evidence 'vector-package.log')
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$base = Join-Path $out 'asr_m6_joint_probe.base.c'
# Extract the exact bytes expected by the independent diagnostic source generator.
python -c "import pathlib, subprocess, sys; pathlib.Path(sys.argv[1]).write_bytes(subprocess.check_output(['git', 'show', '0498de13dcd61bdc4745e3cbbb67f8b23a7f0006:ps/driver/asr_m6_joint_probe.c']))" $base
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python scripts/build/generate_u3_btt17_diag_source.py --base $base `
    --patch scripts/build/u3_btt17_diag.patch --out "$out/asr_u3_btt17_diag.c" *>&1 |
    Tee-Object -FilePath (Join-Path $evidence 'source-generation.log')
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Copy-Item ps/driver/asr_u3_btt17_board.h "$out/asr_u3_btt17_board.h"
Copy-Item build/u3-trial/control/asr_m6_control_generated.h "$out/asr_m6_control_generated.h"
Copy-Item "$vectors/asr_projection_replay_vectors_generated.h" $out
Copy-Item "$vectors/u3_btt17_group_v1.bin" $out
Copy-Item scripts/build/build_u3_btt17_diag_guest.sh $out
Copy-Item tests/dma/board/run_u3_btt17_diag.sh $out
@'
obj-m += asr_u3_btt17_diag_test.o
asr_u3_btt17_diag_test-y := asr_u3_btt17_diag.o asr_u3_replay_sha256.o
ccflags-y += -DASR_PROJECTION_REPLAY -DASR_U3_BTT17 -I$(src)
'@ | Set-Content -LiteralPath "$out/Makefile" -Encoding ascii
Copy-Item "$out/Makefile" "$evidence/Makefile"
Copy-Item "$out/vectors/manifest.json" "$evidence/vector-manifest.json"
Get-FileHash "$out/asr_u3_btt17_diag.c", $base, "scripts/build/u3_btt17_diag.patch", `
    "$out/asr_m6_control_generated.h", "$out/asr_u3_btt17_board.h", `
    "$out/asr_projection_replay_vectors_generated.h", "$out/u3_btt17_group_v1.bin" -Algorithm SHA256 |
    Format-Table -AutoSize | Out-String | Set-Content -LiteralPath "$evidence/input-hashes.txt"
$guestMk = "mkdir -p '$guest/input'"
& ssh.exe @sshArgs $remote $guestMk *>&1 | Tee-Object -FilePath "$evidence/ssh-stage.log"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$files = @("$out/Makefile", "$out/asr_u3_btt17_diag.c", "$out/asr_m6_control_generated.h", `
    "$out/asr_u3_btt17_board.h", "$out/asr_projection_replay_vectors_generated.h", `
    "$out/u3_btt17_group_v1.bin", "$out/build_u3_btt17_diag_guest.sh", "$out/run_u3_btt17_diag.sh")
& scp.exe @scpArgs @files "${remote}:$guest/input/" *>&1 | Tee-Object -FilePath "$evidence/scp-stage.log"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$buildCmd = "bash '$guest/input/build_u3_btt17_diag_guest.sh' '$RunId'"
& ssh.exe @sshArgs $remote $buildCmd *>&1 | Tee-Object -FilePath "$evidence/arm32-build.log"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$syntaxCmd = "bash -n '$guest/input/build_u3_btt17_diag_guest.sh' '$guest/input/run_u3_btt17_diag.sh'"
& ssh.exe @sshArgs $remote $syntaxCmd *>&1 | Tee-Object -FilePath "$evidence/shell-syntax.log"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
'bash -n exit=0' | Tee-Object -FilePath "$evidence/shell-syntax.log" -Append
$artifacts = @("${remote}:$guest/output/asr_u3_btt17_diag_test.ko", "${remote}:$guest/output/kbuild.log", `
    "${remote}:$guest/output/build_hashes.sha256", "${remote}:$guest/output/input_hashes.sha256", `
    "${remote}:$guest/output/build_identity.txt", "${remote}:$guest/output/firmware/lib/firmware/asr/u3_btt17_group_v1.bin")
& scp.exe @scpArgs @artifacts $out *>&1 | Tee-Object -FilePath "$evidence/scp-results.log"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Copy-Item "$out/kbuild.log" "$evidence/kbuild.log"
Copy-Item "$out/build_hashes.sha256" "$evidence/build_hashes.sha256"
Copy-Item "$out/input_hashes.sha256" "$evidence/input_hashes.sha256"
Copy-Item "$out/build_identity.txt" "$evidence/build_identity.txt"
Copy-Item "$out/asr_u3_btt17_diag_test.ko" "$evidence/asr_u3_btt17_diag_test.ko"
Copy-Item "$out/u3_btt17_group_v1.bin" "$evidence/u3_btt17_group_v1.bin"
@"
Task: U3 BTT17 single-group diagnostic, test-only, deployable=false
Run: $RunId
Build route: ARM32 module cross-build in pinned Ubuntu QEMU guest over SSH
Board/COM/JTAG: NOT ACCESSED
Kernel module execution: NOT RUN
Input vector sizes and hashes: vector-manifest.json
Full command and console output: arm32-build.log
Kernel build output: kbuild.log
"@ | Set-Content -LiteralPath "$evidence/report.md" -Encoding utf8
