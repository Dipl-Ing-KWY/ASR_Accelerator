# One staged direct SMP diagnostic launch

The live preflight and CPU0 tail passed. The first bulk load stalled. Use the [detached retry procedure](retry.md) for all subsequent load and launch actions. The postboot clock command below remains applicable.

**Komma’s next command is `--qualify --sd-absent` from the existing CPU0 halt.** The real read-only preflight at 21:35 passed on board `210512180081`, part `23727093`. It recorded SCU control `3`, config `0x511`, filter `[0x00100000,0xffe00000]`, JTAG latch zero and CPU0 halted at `0xe3c8` with nominal 100 MHz FCLK0. That log does not report watchdog/PCAP/PL330 quiescence. It does not by itself establish exclusive cold-session custody. [Bound artifacts](artifacts.sha256)

## What qualifies the write stages

- Komma records continuous exclusive custody from the physical power-off/POR with the SD out and JTAG selected. The only executed payload was the pinned FSBL on CPU0, and no competing debugger, CPU1 program, media boot, PL configuration, or other master was started during that session. Confirm the full 128 MiB bank is exclusively available to this boot. The historical CPU1 PC sample is point evidence only. Keep CPU1 untouched and let the existing Linux path reset and release it.
- The pinned routed HWH advertises DDR `0x00100000–0x3fffffff`. The bound XSA/PS7 source and live DDR normal state support the DDR decode. The exact FSBL writes probe words at `0x00100000` and `0x00200000` outside the selected bank. Its JTAG path initializes PCAP and can conditionally run post-config PS writes. The address map and the halt alone cannot exclude another agent's occupancy or activity. Custody and the live quiet checks are both required. [Older build/FSBL pairing](../20261204-v06-08-ram-board-preflight/summary.md) · [AMD DDR and OCM map](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Address-Map?contentId=YyWiRDziY_R5p9ZPDZc1cg)
- The read-only stage records SWDT mode at `0xf8005000` and CPU0's private watchdog control at `0xf8f00628`, requiring enable bit 0 clear for both. CPU1 private watchdog state rests on the cold-session history without suspect secondary execution. It records PS DEVCFG STATUS at `0xf8007014`, requiring an empty command queue, queue not full and both FIFOs empty. Those are current PS-side observations. They cannot establish prior PL activity or rule out a previously programmed autonomous fabric. [AMD SWDT mode](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-XWDTPS_ZMR_OFFSET-Details?contentId=By12~sYsDAH7GekzEPxguA) · [CPU watchdog control](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-Watchdog_Control_Register-Details) · [DEVCFG STATUS](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-XDCFG_STATUS_OFFSET-Details?contentId=RTbyzblxoNiuFCSaaTaEVw)
- Read the secure PL330 manager state and all eight channel status low nibbles through PA, require all stopped, and require DBGSTATUS idle. Check CR0's eight-channel encoding to reject an all-zero hidden secure view. No DMA command or status clear is issued. This is a gate for the current PS configuration. The cold record excludes unmanaged DMA from media, network and PL. If custody is unavailable or any required read is inaccessible, preserve the halt and stop before CPU0 changes or DDR writes. [AMD PL330 register summary](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-Summary?contentId=6~ijoNmaOQh0LWRDxZv5Vw) · [manager state](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-XDMAPS_DS_OFFSET-Details?contentId=rznRhHzaoyCLtKdAUJ8btQ) · [debug busy](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-XDMAPS_DBGSTATUS_OFFSET-Details?contentId=G_M_kEmpLxJYL8dX3Be94Q)

## Execute one stage at a time

Komma only. Run these from the checkout. Preserve the same physical custody and commands for all stages. Do not copy the commands into a batch that advances automatically. On any failure stop, preserve the current state and logs, and do not retry without review. If the temporary FSBL breakpoint was not retired, the launch harness refuses an occupied breakpoint table. Use the owning debug client to clear only the identified CPU0 hardware breakpoint; never clear another client's or CPU1's breakpoint. If ownership is ambiguous, stop.

```powershell
function Assert-SmpScript($Path, $Hashes) {
    if ((Get-FileHash -LiteralPath $Path).Hash -notin $Hashes) { throw "Script hash mismatch: $Path" }
}
function Invoke-SmpStage($Mode, [string[]]$StageArgs) {
    $script = 'scripts/verification/w0_smp_staged_launch.tcl'
    Assert-SmpScript $script @(
        '9d290b87d689a2778d53539a499daacbd148c24914518360675504465a535d90'
        '08794757fdb8a94f04b6dd177d8c7bce4a7d9d0f3fb1c5d1a950499dc15de568'
    )
    $stamp = Get-Date -Format yyyyMMdd-HHmmssfff
    & 'D:/vivado/2025.2/Vivado/bin/xsdb.bat' $script $Mode @StageArgs 2>&1 |
        Tee-Object "build/w0-ram-board-preflight/smp-staged.$($Mode.TrimStart('-')).$stamp.log"
    if ($LASTEXITCODE) { throw 'Stage stopped. Preserve the log and target state.' }
}
$custody = '--confirm-cold-fsbl-only-no-sd-no-competing-masters'
# First command. Read-only, safe even while custody is still being determined.
Invoke-SmpStage '--qualify' @('--sd-absent')
```

Require `OBSERVED_PS_QUIET_ONLY ownership_requires_operator_history` and the custody record above. Then invoke this command separately.

```powershell
Invoke-SmpStage '--cpu0-tail' @($custody)
```

The script selects CPU0 only. It checks SCTLR/ACTLR/SCR, TTBCR/TTBR0/DACR, the physical first-level descriptors and eight core-view words. The continuous exact ELF history and executable identity-mapped tail provide the fetch basis. CPSR `0x400001df` masks A, I and F in ARM SYS mode. Seven XSDB `stpi` instructions invalidate the I-cache and predictor, order the operations and clear SCTLR control. Each step requests one instruction with a 3000 ms host wait and then verifies the stopped PC. The last halt is `0xe3e4` before WFE. The script rechecks M/C/I off, L2 off, PS state and unchanged CPU1 reset/clock control. A timeout is a stop, regardless of whether XSDB returns a timeout error or returns before the core is observed halted. Require `OBSERVED_CPU0_ONLY_TAIL_DONE`.

```powershell
Invoke-SmpStage '--load' @($custody)
```

Require three `PA_READBACK` hashes and `OBSERVED_THREE_PA_PAYLOADS_ONLY cpu0_still_halted`. The only target writes are explicit byte-sized `mwr -address-space PA -size b -bin -file ... address count` operations for the following fixed files. Installed Vivado source resolves PA in the selected CPU target's memory-context table and sends that context, exact address, byte access size and explicit count through TCF Memory set. This path avoids default-context download behavior, automatic halt/entry updates and cache-bypass options. Independent PA Memory get reads at most 16 KiB per command into new files and SHA-256 checks the entire byte stream. The raw transfers all end within the separately checked wrapper/payload geometry. The Linux-owned OCM vector at `[0,12)` is outside these debugger writes. [SMP layout](../20261204-v06-08-direct-smp-review/summary.md)

| Fixed file | Physical staging interval |
|---|---|
| `zImage` | `[0x0a100000,0x0a5d5cd0)` |
| `direct-smp-diag.dtb` | `[0x0b000000,0x0b0038dd)` |
| `initrd.cpio.gz` | `[0x0b010000,0x0b010529)` |

After load succeeds, start the receive-only capture in a second PowerShell terminal. Use only the known COM6 wiring. The script asserts neither DTR nor RTS, sends no UART bytes, and saves raw bytes for up to 60 seconds or 256 KiB. Wait for `RECEIVE_ONLY_READY` before the next stage.

```powershell
$uart = 'scripts/verification/capture_w0_smp_uart.ps1'
if ((Get-FileHash -LiteralPath $uart).Hash -notin @(
    '241752e28ac04a393bfe92929946e0e8c19f4f35ecf9d3bd1c7a11fc21b8a7e2'
    '4265c93acff07bbae5eda898c64168f8833484bf2a6dd3cc4d477c920f26dde3'
)) { throw 'UART script hash mismatch' }
& $uart
```

With the receiver running, invoke the following once. This reads all three payloads back again and rechecks the halt and quiet state. Only then does it set and read back ARM SVC CPSR `0x400001d3`, R0=0, R1=`0xffffffff`, R2=`0x0b000000` and PC=`0x0a100000`. The A/I/F masks remain set. Then it issues one CPU0 `con`. It never uses the earlier CPU1 hold path. [ARM Linux entry contract](https://docs.kernel.org/6.12/arch/arm/booting.html)

```powershell
Invoke-SmpStage '--launch' @($custody, '--confirm-receive-only-console-ready')
```

Require a single ordered kernel/CPU1/SMP/PID1 trace and `OBSERVED_SMP_UART_ONLY`. If the receiver times out or the witness is partial, preserve evidence and stop. After a successful same-boot serial witness, issue only the separate read-only clock snapshot. Compare its nominal hardware clock predicate with the preboot FSBL receipt. The two samples provide register evidence. Linux CCF and physical-frequency measurement remain separate.

```powershell
$clockScript = 'scripts/verification/w0_smp_readonly_2025_2.tcl'
Assert-SmpScript $clockScript @(
    '796fadf42f39dc68452e82ca2932ccb315224f5f5f67089e57d7c1e2b7ad9c37'
    '6e950f2b07b17d9a515c94b74f80fe5a3ba6bceb1b6f977ca223452caa932758'
)
$stamp = Get-Date -Format yyyyMMdd-HHmmssfff
& 'D:/vivado/2025.2/Vivado/bin/xsdb.bat' $clockScript --linux-clock --sd-absent 2>&1 |
    Tee-Object "build/w0-ram-board-preflight/smp-post-clock.$stamp.log"
if ($LASTEXITCODE) { throw 'Postboot clock observation unavailable. Preserve the logs.' }
```

No FPGA operation, persistent media operation, DMA start, owner admission or FFN3 job is included. The original SD rollback remains a separate cold power-off operation coordinated by Komma.

## Verification scope

`python -B tests/dma/board/test_w0_smp_staged_launch.py -v` passed eight exact Tcl phase fixtures. `pwsh -NoProfile -File tests/dma/board/test_w0_smp_uart_receipt.ps1` passed four offline capture-parser fixtures. Five Vivado context fixtures and four direct SMP layout fixtures passed. Supervisor read installed Vivado 2025.2 command source, SHA-256 `0b5f6b92455330b3ef2491984f327f49d2e49dea79bd5387c8ed14249247ff09`, for step, register, breakpoint, continue and PA memory service semantics. The configured GPT-6 Luna High preparation and verification roles checked the available prior evidence and flagged custody and transfer bounds. Their native shell provisioning failed on fresh reads, so final source and host execution were checked locally by the supervisor. Komma’s SCU preflight is the only new live receipt used here. No hardware commands were executed in this worker.
