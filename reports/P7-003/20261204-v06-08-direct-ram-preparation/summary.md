# W0 direct RAM handoff preparation

**Linux entry is blocked. The next bounded action is one read-only CPU1 PC sample, if XSDB permits the read while CPU1 is running.** The new command is for root in the separately coordinated physical session. This run began at `f86b6ac`, left the board and PetaLinux alone, and did not rebuild the `ba580cc` kernel or FIT.

## Observed handoff state

The recorded 20:20 read-only context and numeric CP15 logs match the expected board, latch zero, FSBL breakpoint `0xe3c8` and opcode `ee070f15`. Their full hashes are in [artifacts.sha256](artifacts.sha256). The clock predicate still sees FCLK0 control `0x00300600`, PLL `0x00036008`, lock `0x3f` and gate zero. DDRC reports normal mode `1`, OCM config is `0x18`, A9 reset control reads zero, and the watchdog mode word is `0x1c0`. A normal DDRC mode supplies no ownership evidence. The watchdog word alone does not certify every watchdog or timer path.

CPU0 CPSR `0x4000005f` is ARM System mode with IRQ unmasked and FIQ masked. `SP=0xffff5ff0` is in the FSBL high-OCM range. Numeric XSDB `rrd -no-bits cp15 1` reports `SCTLR=0x08c51879` (M=1, C=0, I=1) and `ACTLR=0x47`. CPU1 state is `Running` with no verified PC, park loop, or outstanding-traffic state.

The exact linked FSBL tail at `0xe3c8` invalidates instruction cache and branch prediction, issues DSB/ISB, writes SCTLR zero at `0xe3dc`, issues ISB, and enters its WFE loop at `0xe3e4`. The debugger stopped before these instructions. Running the tail from observed System mode with IRQ unmasked would not establish the Linux entry contract, and the tail does not deliver boot arguments or branch to Linux. A future transition needs a proved privileged ARM state, interrupt masking before execution, live translation and cache synchronization for every written/executed range, CPU1 disposition compatible with the intended Linux boot, and the exact `r0`, `r1`, and physical FDT pointer in `r2`. A raw SCTLR write from the debugger does not prove those conditions. No trampoline or FSBL advance is approved here. The exact check-03 early PS DEVCFG and FPGA-reset writes make that U-Boot path unsuitable for the untouched-PL first witness. [Previous instruction audit](../20261204-v06-08-ram-entry-gate/summary.md)

## Deterministic range check

The run-28 linked wrapper has file extent `0x4d5cd0`, stack top `B+0x4d6ce8`, a 64 KiB workspace and an additional 16 KiB overlap guard. The reviewed single FDT memory bank is `[0,0x40000000)`. For page-aligned zImage base `B`, the linked wrapper uses `(B+0xa8) & 0xf8000000` as its candidate bank base. The linked FDT routine keeps that base inside the single advertised bank and the image destination is the base plus `0x8000`. The arithmetic checker restricts to the no-self-copy branch where `D+0xc35d60 <= B+0x1b4`. It then checks a full output/BSS extent of `0xc5c710` bytes, a possible aligned 16 KiB table before `D`, wrapper plus stack/workspace/guard, the **final** FDT byte count and the exact `0x238`-byte initramfs. All extents must fit the DDR-only class `[0x00100000,0x40000000)` and avoid each other and the supplied occupied ranges. This rejects the first bank bucket’s output in low OCM, regardless of apparent free space around the input image.

`scripts/verification/w0_direct_ram_bounds.py` emits `ARITHMETIC_ONLY_PLACEMENT_UNQUALIFIED`. Its tests use synthetic addresses. The result assumes the exact reviewed bank geometry and does not prove Linux’s acceptance of the ultimate FDT placement, the live stack watermark, real DDR ownership, FSBL/CPU1 liveness, or that unlisted masters are quiescent. No physical load, stack, decompression or FDT address is selected. Before any launch, stage one exact final FDT with the physical initrd bounds, preserve W0/SD/PL330 and other prohibited devices disabled, and reconcile its reservation map, the actual entry contract and all live write ranges. [Run-28 linked artifact layout](../20261204-v06-08-ram-linux-candidate/kernel-layout.json)

## Root-only next observation

The snapshot requires the exact CPU0 PC, CPSR, SP, opcode, clock, PS registers, SCTLR and ACTLR before selecting CPU1. It attempts exactly one `rrd -no-bits pc` on CPU1, with `state` checks bracketing the read, then rechecks CPU0. Installed XSDB syntax and mocks passed. Availability of a running-core read on this live target is unknown. A returned PC is a point sample and cannot establish a park loop. A refusal or changed execution state terminates the script and leaves recovery to the physical coordinator. There is no `stop`, resume, register write, download, PL command, or automatic fallback.

```powershell
# Root only, after independently confirming the same session and physically absent SD.
$script = 'scripts/verification/w0_fsbl_cpu1_sample_only.tcl'
if ((Get-FileHash -LiteralPath $script).Hash -ine 'd3f6aba9aba1cd22926dee432c66e14329da948d442539576d67ea34dc0d1f1d') {
    throw 'CPU1 sample script hash mismatch'
}
$stamp = Get-Date -Format yyyyMMdd-HHmmss
& 'D:/vivado/2025.2/Vivado/bin/xsdb.bat' $script --sd-absent 2>&1 |
  Tee-Object "build/w0-ram-board-preflight/fsbl-cpu1-sample-only.$stamp.log"
if ($LASTEXITCODE) { throw 'CPU1 observation incomplete. Preserve state and log.' }
```

If the running read is unavailable or inconclusive, the remaining CPU1 requirement is an independently reviewed secondary-core observation or park/handoff method with explicit recovery and Linux SMP semantics. Do not treat a debugger halt as a read fallback. The prior stock SD cold-boot rollback is unchanged and separately coordinated. [Rollback procedure](../20261204-v06-08-ram-board-preflight/summary.md)

Six new host tests passed for no-self-copy, OCM, overflow, alignment, occupied and half-open boundary cases, and for CPU0 guard, read-only CPU1 command sequence, no retry and no recovery writes. Four existing context tests and ten RAM policy tests also passed. The Luna High verification role independently checked the CPU1 evidence and XSDB help. The preparation role’s command environment failed to launch, so the supervisor used the actual local ELF and linked disassembly to bind the interval constants.
