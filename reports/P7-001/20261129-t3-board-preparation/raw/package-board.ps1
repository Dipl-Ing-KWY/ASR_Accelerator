param([string] $OriginalRoot='D:/Github_Project/ASR_Accelerator',
      [string] $Candidate='build/t3-board-candidate',
      [string] $Package='build/t3-navigator-board-pair')
$ErrorActionPreference='Stop'
$root=(Get-Location).Path
$folder=(Resolve-Path $Candidate).Path
$run=(Resolve-Path "$Candidate-run").Path
if ((Get-Content "$run/exit.txt" -Raw).Trim() -ne '0' -or
    !(Select-String -Path "$run/console.log" -Pattern '^PASS: NAVIGATOR_PROJECTION_SYSTEM_IMPLEMENTED$')) {
    throw 'Vivado did not finish the candidate build'
}
$bit=Join-Path $folder 'navigator_projection_system.bit'
$bin="$bit.bin"
if (!(Test-Path $bin)) {
    $bif=Join-Path $folder 'candidate.bif'
    "all: { $($bit.Replace('\','/')) }" | Set-Content -LiteralPath $bif -Encoding ascii
    Push-Location $folder
    try {
        & bootgen -arch zynq -image $bif -process_bitstream bin *> "$folder/bootgen.log"
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    } finally { Pop-Location }
}
if (!(Test-Path $bin) -or !(Test-Path "$folder/bootgen.log")) { throw 'missing bootgen conversion evidence' }
@{bit_sha256=(Get-FileHash $bit).Hash;bin_sha256=(Get-FileHash $bin).Hash;
  command=@('bootgen','-arch','zynq','-image',"$folder/candidate.bif",'-process_bitstream','bin')} |
    ConvertTo-Json | Set-Content "$folder/bootgen-result.json" -Encoding utf8
& python "$root/tests/dma/board/package_t3_navigator_board_pair.py" --original $OriginalRoot --candidate $folder --out $Package
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$packagePath=(Resolve-Path $Package).Path
$archive="$packagePath.tgz"
& tar.exe -czf $archive -C (Split-Path $packagePath) (Split-Path $packagePath -Leaf)
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& tar.exe -tzf $archive
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Get-FileHash -LiteralPath $archive
