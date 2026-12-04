# Guarded PS-only transition from the pinned FSBL halt

**The remaining live gate is continuous cold-start ownership.** The 20:20 and 20:36 logs establish latch 0, CPU0 halted at `0xe3c8`, SYS/ARM CPSR `0x4000005f`, SP `0xffff5ff0`, SCTLR `0x08c51879`, ACTLR `0x47`, A9 reset/clock control zero, DDRC normal, OCM config `0x18`, raw PS watchdog mode `0x1c0` and nominal 100 MHz FCLK0. CPU1 was reported Running with one PC sample at `0xffffff34`. That PC lies in AMD's documented reserved CPU1 startup region and is consistent with the wait path. The sample neither identifies the instruction nor establishes the preceding history. No read of that protected region is needed or permitted here. [Pinned logs and ELF](artifacts.sha256) · [AMD UG585, Starting Code on CPU 1](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Starting-Code-on-CPU-1)

AMD's cold JTAG sequence establishes BootROM waiting for the debugger after POR and specifies that CPU1 remains in WFE until the prescribed wake operation. With SD physically out, the JTAG strap selected at POR, and continuous exclusive custody from POR through the exact FSBL-only session, the documented park is sufficient to apply the documented CPU1-only stop. The owner must be able to account for the session, including absence of a secondary handoff, SEV, mailbox writes, another executable or debugger, and any running external bus master. Confirm custody from the existing record. The latch and PC cannot replace it. The transition asserts CPU1 reset (bit 1) before stopping CPU1 clock (bit 5) and leaves CPU0 and PERI fields untouched. [AMD UG585, JTAG sequence](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Example-JTAG-Boot-Sequence) · [boot strap sampling](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Boot-Mode-Pin-Settings) · [A9 CPU reset/clock register](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-A9_CPU_RST_CTRL-Details)

If custody cannot be established, leave the current halt untouched. The smallest recovery baseline requires Komma or the physical owner to power off, keep the SD removed, select JTAG before POR deassertion and power on with stable board power/clock. Stop at the resulting BootROM baseline, without downloading or running anything. This restores the documented CPU1 wait history but does not restore the witnessed 100 MHz clock, initialized DDR or FSBL halt. Reestablishing those would require a separately reviewed initialization stage. The pinned FSBL itself writes DDR probes at `0x00100000` and `0x00200000` (stores at `0xe194` and `0xe1a8`) and calls `InitPcap` at `0xe1d8` before JTAG decode at `0xe224`. The linked PCAP initializer unlocks DEVCFG at `0x2f64`, and the JTAG path can call `ps7_post_config` at `0xe3b0`. The saved halt cannot tell whether that conditional ran. A fresh run of the existing FSBL is outside this stage's no-DDR-write/no-payload/no-PL-control boundary.

## Exact guarded actions for Komma

After review, use the commands below **one stage at a time**. Use only the first command while custody is unresolved. The second and third commands require the owner to confirm cold FSBL-only custody, SD absence and exclusive debugger ownership, and to review the immediately preceding successful log in the same session. If the read-only preflight reports the tail guard unavailable, do not advance to the CPU0 step. A debugger error, changed fingerprint, unexpected PC or mismatch stops this procedure. Preserve the log and current halt, including partial state. No retry, reset, resume or CPU1 release is part of recovery. The CPU1 write path makes a best-effort attempt to restore the observed SLCR lock even when a write or readback fails. [AMD UG585, SLCR lock status](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-SLCR_LOCKSTA-Details)

```powershell
# Root only. Run each invocation separately after the prior stage is reviewed.
$script = 'scripts/verification/w0_ps_entry_transition.tcl'
$expected = @(
    'a634f2c1e363461b382f8e0c6d81b64b1bb0dca8db6c2cd4d10971917aebbf01' # Git LF
    '8a8174187dc84dbf7eb9c3f541aba507c2ddee87103366638e6ce68d39b852ad' # Windows CRLF
)
function Invoke-PsEntryStage($stage, $confirmation) {
    if ((Get-FileHash -LiteralPath $script).Hash -notin $expected) { throw 'Harness hash mismatch' }
    $stamp = Get-Date -Format yyyyMMdd-HHmmssfff
    & 'D:/vivado/2025.2/Vivado/bin/xsdb.bat' $script $stage @confirmation 2>&1 |
        Tee-Object "build/w0-ram-board-preflight/ps-entry.$($stage.TrimStart('-')).$stamp.log"
    if ($LASTEXITCODE) { throw 'Stage stopped. Preserve the log and hardware state.' }
}
Invoke-PsEntryStage --preflight @()
# Only after matching read-only preflight and owner confirmation:
Invoke-PsEntryStage --cpu1-stop @('--confirm-cold-fsbl-only-sd-absent')
# Only after OBSERVED_CPU1_RESET_CLOCK_STOP_ONLY and explicit review:
Invoke-PsEntryStage --cpu0-tail @('--confirm-cold-fsbl-only-sd-absent')
```

In the first stage, the chain must contain the recorded board and part IDs, and CPU0 must match the pinned halt, PS registers and all seven tail instructions plus the WFE boundary. On CPU1 stop the AP0 writes are SLCR unlock, CPU1 reset `0x02`, CPU1 reset plus clock stop `0x22`, and SLCR re-lock. Every stage is read back, including final clock and DDR state and unchanged CPU0 halt.

The existing FSBL tail is preferable to a new trampoline here. The exact opcodes already reside in place. The script checks CPU1 containment, L2 control off, a short-descriptor TTBR0 with base `0x14000`, TTBCR zero, DACR domain 15 access and physical descriptor `0x00015de6` for the identity-mapped executable section at VA zero. It writes CPSR `0x400001df` to mask asynchronous abort, IRQ and FIQ while retaining SYS and ARM state. It then steps only `e3c8 e3cc e3d0 e3d4 e3d8 e3dc e3e0`. These invalidate I-cache and branch prediction, fence, and write SCTLR with R4 zero. Each step requests one instruction with a 3000 ms debugger wait and independently checks the exact halted PC. The last halt is `0xe3e4` **before** WFE. Read back SCTLR M/C/I off, the interrupt masks, CPU1 containment and PS baselines. CP15 groups 2/3 and the AP0/step exchange have no live receipt yet. Any inability to read and match them is a stop. The existing external debugger commands were checked against installed Vivado 2025.2 Tcl source.

`OBSERVED_FSBL_TAIL_ONLY ... linux_abi_unqualified` records this cleanup only. The later UP candidate still needs the actual ARM entry contract (including SVC, R0/R1/R2 and the physical DT), proof of exclusive use of the full proposed 128 MiB bank and every payload and wrapper range, watchdog and external DMA quiescence. Normal DDR, the nominal clock and a UP DT are insufficient by themselves. There is no payload staging or combined launch command in this procedure. [ARM Linux boot protocol](https://docs.kernel.org/6.12/arch/arm/booting.html) · [existing UP geometry and artifact hashes](../20261204-v06-08-direct-up-review/summary.md)

## Offline verification

`python -B tests/dma/board/test_w0_ps_entry_transition.py -v` ran six tests successfully with Tcl doubles. They verify read-only preflight and refusal without confirmation or on changed board, latch, SLCR lock, or CPU control state, exact CPU1 writes and re-lock on failed reset readback, refusal before CPU0 mutation on invalid CPU1/L2/translation/opcode evidence, the seven expected single steps, and no retry on unexpected PC. The configured GPT-6 Luna High preparation role checked the exact FSBL and historical logs. The independent GPT-6 Luna High verification role reviewed the AMD cold-start and reset contract. Its native sandbox launcher was unavailable, so the supervisor ran the Tcl fixtures via local approval. No XSDB, board, USB or serial operation, VM startup, build or SD access occurred.

The existing `python -B tests/dma/board/test_w0_direct_ram_entry.py -v` and `python -B tests/dma/board/test_w0_direct_up_review.py -v` suites passed six and two tests respectively. All six hashes in this report's manifest matched. The PowerShell runbook parsed without being executed.
