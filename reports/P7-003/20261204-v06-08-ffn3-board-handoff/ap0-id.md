# One read-only W0 transport observation

**Completed by Komma.** The nine-word result is recorded in the [SMP Linux resource review](linux-resource-review.md). For a current-session recheck use the [consolidated read-only batch](board-batch.md).

Keep the current volatile PL configuration and CPU0 halted at `0xe3c8`. The existing cold logs establish the pre-read state. No W0 register value has been observed. Komma may make one APU/AP0 ID read after independently confirming exclusive ownership of the same powered session, JTAG selected, SD absent and no residual command in flight. If the session or board state has changed, stop here.

| Actual receipt in `build/w0-ram-board-preflight/` | Observation | SHA-256 |
| --- | --- | --- |
| `cold-checkpoint-only.20261204-230912578.log` | Fresh connection confirmed `0xe34c`, fabric held in reset and nominal 100 MHz | `94d09a1cdcdbbaeeab2d4f2be666796e1c88fa4d5c08f8a1a928a17366d3fab8` |
| `cold-pl.program.20261204-230922251.log` | One volatile load reached Xicom EOS. FSBL loaded `f802000f` with PCFG_DONE at `0xe350` | `cfa84fd2527ec532325747f543a1b0997b721a00391f21c1b0f92c3c6a84c5b8` |
| `cold-release-finish.20261204-231008481.log` | Fresh connection confirmed successful `ps7_post_config` return, reset `0`, shifters `0xf` | `1ec35379516c4ebbb0d3beebb7048a486a1f321fcf1ab8aa14297f919907053a` |
| `cold-release-readonly.20261204-231022630.log` | CPU0 halted at `0xe3c8`, reset `0`, shifters `0xf`, register-derived FCLK0 `99999999` Hz nominal, bitstream hash `7445626b2862c291bc3069688743cd9f1011f3e0c569e70b2c7aa1f8389b09e4` | `a91d22839d0f3f02df982bd718be50432dd1473aa126a7dfb78485525a2f4ddc` |
| `cold-pl.witness.20261204-231058983.err.log` | First Cortex-context W0 read refused even with the read-only local map | `83fe0d30901fa73a495f0f28426caf3b56aa8dd9d0cfb38cff879ef91a9466ff` |

Installed Vivado 2025.2 `hw_server.exe` contains the exact diagnostic `PL AXI slave ports access is not allowed` alongside the unmapped-address diagnostic. Installed `xsdb.tcl` sends `MemoryMap set` to the active target context (`memmap`, `update_memory_map`). Explicit `mrd -address-space AP0` resolves a distinct memory context via `get_address_spaces` before `Memory get`. `memmap -list` reports the client's map table. This explains why a Cortex map entry alone cannot establish server permission. A read-only four-byte map on the APU and one non-forced AP0 read test the alternative. Whether AP0 receives or needs the APU map is still a live transport question. `loadhw` applies at the top-level parent and does not provide the same one-word read-only scope. The script refuses a client with global forced access enabled. [AMD XSDB command reference](https://docs.amd.com/api/khub/documents/FYdDZHhzHXWOpbeGtXZIMQ/content)

The run-26 HWH places `M6_AXI` at `0x43c40000–0x43c4ffff` on `M_AXI_GP0`. The historical XSA's `navigator_ps.hwh` corroborates the base address and the XSA remains historical PS-init evidence. AMD documents the DAP path into the PS interconnect and the PL general-purpose AXI path. Those facts establish the intended access route. The single observation still has to establish a server-permitted transaction and a value returned from W0. [AMD DAP](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Debug-Access-Port-DAP) · [AMD interconnect connectivity](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Connectivity)

## Komma only

Run once from the checkout with the existing exclusive `hw_server` confirmed listening on loopback port `3121`. The installed `connect` only auto-launches for the exact `127.0.0.1` URLs. The script uses `localhost` to fail on a missing listener. Preconditions recheck the cable and part IDs, JTAG latch, EOS, CPU0 PC/opcode, FSBL mappings, DDRC, reset, shifters and clock. The HWH and program/release receipts are hash-checked before connect.

```powershell
$vivado = 'D:/vivado/2025.2/Vivado'
$pins = @{
    'scripts/verification/w0_ap0_id.tcl' = '49d093ff7869e173b6d41dc6574e8fae91d3b9cd31ae29eb70d56ec7fde726f6'
    'scripts/verification/w0_cold_pl_witness.tcl' = '4ab56b4cb85ff0c7c5490fe95d8a90019973fbe202f33c27d21cd5ab9899a8a3'
    "$vivado/scripts/xsdb/xsdb/xsdb.tcl" = '0b5f6b92455330b3ef2491984f327f49d2e49dea79bd5387c8ed14249247ff09'
    "$vivado/bin/unwrapped/win64.o/hw_server.exe" = 'b1a161f04e02478fe983ad3500648b8f41db2e302a14638880d236402d8374e0'
}
foreach ($file in $pins.Keys) {
    if ((Get-FileHash -LiteralPath $file -ErrorAction Stop).Hash -ine $pins[$file]) { throw "Hash mismatch $file" }
}
$script = (Resolve-Path -LiteralPath 'scripts/verification/w0_ap0_id.tcl').Path
if ($script -match '["%&|<>^!\r\n]') { throw 'Unsupported command path characters' }
$stem = "build/w0-ram-board-preflight/cold-pl.ap0-id.$(Get-Date -Format yyyyMMdd-HHmmssfff)"
$command = '/d /s /c ""{0}/bin/xsdb.bat" "{1}" --confirm-exclusive-cold-jtag-sd-absent"' -f $vivado,$script
$job = Start-Process $env:ComSpec -ArgumentList $command -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput "$stem.log" -RedirectStandardError "$stem.err.log"
Write-Host "Wrapper PID $($job.Id). Logs $stem.log and $stem.err.log"
if (!$job.WaitForExit(35000)) { throw 'Host deadline expired. Preserve the session and PID for review. Do not retry or cancel.' }
Get-Content -LiteralPath "$stem.log","$stem.err.log"
if ($job.ExitCode -ne 0 -or @(Select-String -LiteralPath "$stem.log" -SimpleMatch `
    'OBSERVED_W0_AP0_ID_ONLY address=43c40000 value=4d4a5631 no_dma_no_admission').Count -ne 1) {
    throw 'AP0 ID observation did not pass. Preserve the board and logs.'
}
Get-FileHash -LiteralPath "$stem.log","$stem.err.log"
```

The host wait bounds the operator's wait, and an outstanding debugger transaction can survive it. Missing result, policy refusal, wrong ID, late response or any state change stops this stage. No alternate read, forced access, further fabric programming or CPU resume is in this handoff. A passing ID qualifies only this one transaction in this session. Build/profile/idle, IRQ, HP0 backing and admission all remain pending.

Host verification used `D:/Python/python.exe -B tests/dma/board/test_w0_ap0_id.py -v` (4 PASS) and `D:/Python/python.exe -B tests/dma/board/test_w0_cold_pl_witness.py` (10 PASS). The new Tcl tests exercise the exact 4-byte map and transaction, malformed preconditions, refusal, wrong ID and a late response. Live transport remains unverified.
