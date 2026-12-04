# W0 RAM entry gate after the FSBL witness

**Next step is one read-only snapshot of the halted FSBL. Payload staging remains blocked.** This review starts from clean `ba580cc`. All 33 run-28 artifact hashes matched. The `19:32` FSBL-only log hashes to `c1c49c9a0bd8d957fecff1634efe6b1b053067c940e1a1048c3194462a9ec039` and records mode zero, PC `0xe3c8`, control `0x00300600`, PLL `0x00036008`, lock `0x3f`, gate zero and effective bypass zero. This is a nominal clock witness. The latest CPU, DDR and watchdog state have yet to be collected. The review did not use the board, serial or XSDB, rebuild images, or start the VM.

## Exact evidence and decision

The retained FSBL ELF (`a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f`) identifies `0x0000e3c8` as `FsblHandoffJtagExit`. Its first opcode is `ee070f15`. I-cache and branch-predictor invalidation plus DSB/ISB are followed by `mcr p15,0,r4,c1,c0,0` with `r4=0` at `0x0000e3dc`; `0x0000e3e4` is its WFE loop. The original break stops **before** those instructions. A direct jump from `0xe3c8` would bypass that transition and does not establish ARM Linux entry state. Direct entry is worth considering only as a separate review of the exact cache/MMU handoff, privilege and interrupt masks, secondary CPU and DMA quiescence, `r0/r1/r2` and final FDT, initial watchdog state and all physical payload/scratch ranges. No register edits, breakpoint advance, payload addresses or launch command are selected now.

The check-03 flat U-Boot (`3e8f72478bf7c82d993b59759e9997295d06001d833074051215038b049405b4`) and its ELF/map remain paired with control FDT `be6f90025ee0de5a50e5753ad45c640feecb0827cf468c2d17b2a195688f9537`. New instruction-level deductions from those exact bytes are as follows.

| Finding | Consequence |
|---|---|
| `_main` at `0x04000628` loads `SP=0xffff1f30`. `board_init_f_alloc_reserve` subtracts `0x8d0` and aligns to 16 bytes, producing `0xffff1660` before further calls. The high-OCM window intersects the original FSBL’s zero-fill extent. | The value is an initial bound, not a stack low-water mark or proof that the FSBL can relinquish the range. |
| `board_init_f` dispatches the flat init sequence from `0x04038bf0`. Entries 1, 36, 45, 48 and 49 are `fdtdec_setup`, `reserve_fdt`, `reloc_fdt`, `setup_reloc`, and a no-op `clear_bss`. `reloc_fdt` conditionally copies `fdt_totalsize` and updates the GD pointer. `_main` then branches to `relocate_code` and zeros BSS after relocation. | The appended FDT at `0x0404f088` overlaps the linked BSS envelope at the original base, but its pre-relocation copy exists. Prove the actual source remained intact until the copy, the destination and length, and that the later BSS clear is disjoint from the copied FDT. |
| `relocate_code` at `0x040006c0` copies from `__image_copy_start=0x04000000` through `__image_copy_end=0x040475f8` (exclusive) and then applies relative relocations. The flat source at the linked origin would extend to `0x040527b8`; the relocator does not copy the appended FDT with the monitor. | These are linked intervals only. Neither staging at the old binary’s address nor guessing an alternate address proves early or final occupancy. The configured malloc arena is `0x1400000` bytes. |
| `arch_cpu_init` is init entry 10, before DDR/FDT reservation and the relocation breakpoint. The actual instructions store to `0xf8007034` and `0xf8007028` in PS DEVCFG, `0xf8000910` for OCM mapping, and `0xf8000240` for FPGA reset control. | A breakpoint at `relocate_code` would already have crossed these PS and FPGA-control writes. It cannot serve as this run’s no-PL-control observation. A future U-Boot-only observation needs explicit review of these writes and a bounded early stack/control-FDT destination. |

No DDR transfer window is selected. Architectural DDR `[0x00100000,0x40000000)` excludes LOWOCM aliases below 1 MiB and high OCM at `[0xfffc0000,0x100000000)`. That identifies an address class only. Even after CPU state is measured, bound the live FSBL, secondary core, U-Boot pre-LMB writes or direct-loader writes, zImage wrapper/self-copy, stack/workspace and output/BSS, and final FDT/initrd reservations. A U-Boot route must additionally resolve actual GD, relocation and malloc/LMB before any FIT transfer. A direct route must construct and verify the exact Linux FDT/initrd input and establish the documented handoff state. The run-28 FIT still has no load or entry and was left untouched. [Linked kernel and wrapper evidence](../20261204-v06-08-ram-linux-candidate/summary.md)

## One command for root after rechecking physical SD absence

The script opens the debugger connection, requires the recorded chain, exact CPU0 stopped state and PC, latch zero, matching FSBL opcode and the nominal clock predicate. It then reads PS DDR normal-mode status, OCM mapping, A9 reset and raw watchdog mode, plus CPU0 CPSR/SP/SCTLR and CPU1 debugger state. CPU0 selection, halted PC and boot latch are rechecked before disconnecting. A debugger state of `Running` for CPU1 does not prove a WFE park. Raw watchdog mode does not certify every watchdog state. If SCTLR is unavailable under the supported aliases, the script returns a partial snapshot with the debugger register definitions. No hardware writes or executable payload commands occur in either case.

```powershell
# Root only. Confirm SD is still physically absent and the prior halt has not been disturbed.
$script = 'scripts/verification/w0_fsbl_context_only.tcl'
$expected = '1cf3b48d39b8bc3c43257db1011b27178cc64b163b52d565a7fb2af5a719b337'
if ((Get-FileHash -LiteralPath $script).Hash -ine $expected) { throw 'Snapshot script hash mismatch' }
$stamp = Get-Date -Format yyyyMMdd-HHmmss
& 'D:/vivado/2025.2/Vivado/bin/xsdb.bat' $script --sd-absent 2>&1 |
  Tee-Object "build/w0-ram-board-preflight/fsbl-context-only.$stamp.log"
if ($LASTEXITCODE) { throw 'Snapshot incomplete. Do not resume or load anything.' }
```

`OBSERVED_FSBL_CONTEXT_ONLY placement_unqualified` means the inputs for the next placement review were collected. It is not boot admission. On a failure leave the CPU as found, retain the log, and do not load, step, resume or reset as part of this procedure. The existing physical stock SD rollback remains available separately. [Rollback procedure](../20261204-v06-08-ram-board-preflight/summary.md)

Four snapshot mock tests passed with negatives for missing SD confirmation, wrong chain, running CPU0, changed PC/boot latch/opcode, forced bypass, gate, DDR mode and missing SCTLR. The existing clock and memory/input evidence tests were also exercised. GPT-6 Luna High preparation and verification roles reviewed the two paths. The implementation child’s native process provisioning failed, so the supervisor performed the instruction and artifact checks directly. The new XSDB snapshot has been validated against installed command source and mocks and has no live witness yet.
