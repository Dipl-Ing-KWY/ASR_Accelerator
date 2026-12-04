# Cold W0 PL sequence

**Historical procedure.** Komma already completed the cold preparation and programmed the bitstream once. Preserve that session at CPU0 `0xe3c8`. The only proposed next operation is the [single AP0 ID observation](ap0-id.md).

**Komma’s first step is the independently coordinated cold power-off of the running RAM diagnostic.** Retain SD absence and JTAG selection. The following three stages require one exclusive cold session, board `210512180081` and part `23727093`, with no intervening boot, reset, debugger or new configuration.

The pinned ELF calls `ps7_init` at `0xe0c8`. Across all 15 linked initialization tables, the only DEVCFG address is the peripheral `0xf8007000` mask-write of `0x20000000` to zero, which selects the PL POR timer and leaves the programming-reset bit 30 alone. On the successful JTAG path `InitPcap` calls `XDcfg_CfgInitialize`, which unlocks DEVCFG at `0xf8007034` (`0x2f64`). The store at `0x2f4c` is to the driver instance and does not clear INT_STS. The fabric-reset routine that toggles PROG_B is a different path. These instructions show no deliberate erase on the selected success path. They do not prove that the configured fabric and its status survive clock initialization and board-specific startup. Select the CPU0 halt `0xe34c` **after** initialization and **before** the load from INT_STS. [AMD DEVCFG control](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-XDCFG_CTRL_OFFSET-Details)

The installed Vivado 2025.2 `fpga -file` runs Xicom `configProg/configIn` with compatibility checks. The script selects a unique `xc7z020` target explicitly. `fpga -state` reports FPGA EOS, independently of the PS sticky PCFG_DONE flag. AMD examples show that the JTAG BootROM may already set bit 2. Record PS INT_STS before and after the operation and require an EOS transition from unconfigured to configured. The sticky bit is left untouched. [AMD BootROM register examples](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Registers-Modified-by-the-BootROM-Examples)

## Run one stage and review its log before continuing

Use the function below from the checkout. The Tcl itself pins the preserved FSBL ELF and run-26 bitstream. [Artifact manifest](artifacts.sha256)

```powershell
function Invoke-W0ColdStage([ValidateSet('--prepare','--program','--witness')][string]$Mode,
                            [string]$ProgramLog) {
    $script = (Resolve-Path 'scripts/verification/w0_cold_pl_witness.tcl').Path
    $vivado = 'D:/vivado/2025.2/Vivado'
    if ((Get-FileHash -LiteralPath $script).Hash -notin @(
        '7b9b015dd8f5b18df674d600426c9cf4fd19161a02d7699e0e8f9e5204353a9a'
        'fe6f8ee4aa7e955aacb4e040f33e2e1aa0514e1445d2abc29766f626f5415afa'
    )) { throw 'Cold script hash mismatch' }
    if ((Get-FileHash "$vivado/scripts/xsdb/xsdb/xsdb.tcl").Hash -ine
        '0b5f6b92455330b3ef2491984f327f49d2e49dea79bd5387c8ed14249247ff09') {
        throw 'Installed debugger source hash mismatch'
    }
    $stem = "build/w0-ram-board-preflight/cold-pl.$($Mode.TrimStart('-')).$(Get-Date -Format yyyyMMdd-HHmmssfff)"
    $extra = ''
    if ($Mode -eq '--witness') {
        $ProgramLog = (Resolve-Path -LiteralPath $ProgramLog).Path
        $extra = ' "' + $ProgramLog + '"'
    }
    if ("$script$ProgramLog" -match '["%&|<>^!\r\n]') { throw 'Unsupported command path characters' }
    $command = '/d /s /c ""{0}/bin/xsdb.bat" "{1}" {2} --confirm-exclusive-cold-jtag-sd-absent{3}"' -f
        $vivado,$script,$Mode,$extra
    $options = @{
        FilePath = $env:ComSpec
        ArgumentList = $command
        WindowStyle = 'Hidden'
        PassThru = $true
        RedirectStandardOutput = "$stem.log"
        RedirectStandardError = "$stem.err.log"
    }
    $process = Start-Process @options
    Write-Host "Wrapper PID $($process.Id). Logs $stem.log and $stem.err.log"
    $wait = if ($Mode -eq '--program') { 100000 } else { 35000 }
    if (!$process.WaitForExit($wait)) { throw 'Host wait expired. Preserve state and stop; no retry or cancellation.' }
    Get-Content -LiteralPath "$stem.log","$stem.err.log"
    if ($process.ExitCode) { throw 'Cold stage failed. Preserve state and stop.' }
    Write-Host "Review terminal marker in $stem.log"
}
```

1. `Invoke-W0ColdStage --prepare` requires EOS unconfigured and JTAG latch zero. It downloads only the pinned OCM FSBL, takes its existing JTAG path and stops at a temporary hardware breakpoint **before** `0xe34c` executes. Require `OBSERVED_COLD_PC_BEFORE_PCFG_DONE`. It checks the opcodes and address translation, FCLK0 nominal 100 MHz, A9 reset/clock unchanged, all four fabric reset outputs asserted and shifters isolated (`0` or PS-to-PL-only `0xa`). The FSBL’s existing DDR probe stores are part of its setup. [AMD FPGA reset](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-FPGA_RST_CTRL-Details?contentId=7znUyq0PYP1HiKVzuNRtBw) · [Level shifters](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-LVL_SHFTR_EN-Details?contentId=u_YSSId69Q3Le~D0Jj77CQ)
2. `Invoke-W0ColdStage --program` repeats the checkpoint checks, programs the exact volatile bitstream once, checks EOS and then reselects CPU0. It requires the unchanged halt context and PS bit 2 before stepping. It steps `0xe34c`, confirms the CPU loaded bit 2 into R3, steps `TST` and checks Z is clear, and steps the branch to `0xe3b0`. It verifies return R0 zero at `0xe3b4`, PS reset outputs released and shifters `0xf`, and final halted PC `0xe3c8` with the clock still nominal. Require `OBSERVED_COLD_PL_RELEASE`. Unexpected EOS, CPU change or branch result is a stop.
3. `Invoke-W0ColdStage --witness <step-2.log>` checks the same-session release marker and rechecks EOS, PC, clock, reset, shifters and the W0 device-section mapping. It reads nine fixed words, one CPU-context word at a time, in order `00 04 08 0c 14 18 48 4c 60` relative to `0x43c40000`. It stops on the first mismatch. Require `OBSERVED_COLD_W0_IDENTITY_IDLE no_dma_no_admission`. A timeout leaves a possibly outstanding AXI read unresolved. Do not retry or assume cancellation. The sequence contains no CONTROL access, DMA start, Linux execution, flash, SD or reset command.

Tcl requests 8-second debug continues to hardware breakpoints and 3-second waits for the three steps. It checks an overall deadline before every memory transaction and refuses to advance after a late response. The PowerShell wait bounds operator blocking and leaves an uncertain process/session for Komma to assess.

**Offline result.** `python -B tests/dma/board/test_w0_cold_pl_witness.py -v` passed ten tests with Tcl doubles, including EOS with no PS DONE, already-set sticky DONE, changed CPU state, wrong branch flags, bad release/mapping, old build rejection and exact W0 reads. A harmless Windows batch fixture verified the host wrapper’s quoting. Installed command source and linked FSBL bytes were checked locally. No cold programming, register read or hardware tool execution occurred in this turn. The next live fact is the reset/shifter/clock receipt at `0xe34c`, before programming.
