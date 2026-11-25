param(
  [Parameter(Mandatory=$true)][string]$Python,
  [Parameter(Mandatory=$true)][string]$Cxx,
  [Parameter(Mandatory=$true)][string]$OrtSdk,
  [Parameter(Mandatory=$true)][string]$OutputDir
)
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $OutputDir) { throw 'Use a new output directory' }
New-Item -ItemType Directory -Path $OutputDir | Out-Null
$OutputDir = (Resolve-Path -LiteralPath $OutputDir).Path
$OrtSdk = (Resolve-Path -LiteralPath $OrtSdk).Path
& $Python tests/ps_only/runtime/custom_op/make_add_one_graph.py (Join-Path $OutputDir 'add_one.onnx')
if ($LASTEXITCODE -ne 0) { throw "Graph generation failed: $LASTEXITCODE" }
& $Cxx '-std=c++17' '-Ips/ort_custom_op' "-I$OrtSdk/include" tests/ps_only/runtime/custom_op/test_add_one.cc ps/ort_custom_op/pl_custom_op.cc "$OrtSdk/lib/onnxruntime.lib" '-o' "$OutputDir/test_add_one.exe"
if ($LASTEXITCODE -ne 0) { throw "Compilation failed: $LASTEXITCODE" }
# The Windows system DLL search order precedes PATH; use the matching SDK DLL beside the EXE.
Copy-Item -LiteralPath "$OrtSdk/lib/onnxruntime.dll" -Destination "$OutputDir/onnxruntime.dll"
$env:PATH = (Split-Path -Parent (Resolve-Path -LiteralPath $Cxx).Path) + ';' + $env:PATH
& "$OutputDir/test_add_one.exe" "$OutputDir/add_one.onnx"
if ($LASTEXITCODE -ne 0) { throw "Test failed: $LASTEXITCODE" }
Write-Output 'PASS: non-deployable host ORT test (not sherpa/ARM32 acceptance)'
