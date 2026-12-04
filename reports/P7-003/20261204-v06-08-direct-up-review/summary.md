# W0 direct UP RAM image review

**Terminal gate is live-state qualification before any download.** The offline direct UP payload and concrete ranges are verified. The observed CPU1 sample is consistent with the Zynq BootROM wait region. It does not qualify its current instructions, mailbox contents or safe containment. No further OCM fingerprint or repeated CPU1 PC reads are required for this preparation.

## CPU1 strategy and the next review gate

The recorded 20:36 debugger log SHA-256 is `34f40bf1853c4395a5d5512f6399865143f5184d0fface1012f83141b8b5cde3`. It shows CPU1 running after the sample, with PC `0xffffff34`. AMD describes CPU1 executing its initial wait code in high OCM from `0xfffffe00` through `0xfffffff0`. After a system event it takes the destination from the mailbox at `0xfffffff0`. The default mailbox value leads back to the wait instruction. The public sources examined do not identify the instruction at `0xffffff34`. UG585 warns against accessing the reserved span before CPU1 successfully starts. Accordingly there is no OCM dump, checksum, mailbox read, `SEV`, breakpoint, halt, or reset in this procedure. [AMD UG585 APU state after reset](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/APU-State-After-Reset) · [AMD UG585 Starting Code on CPU 1](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Starting-Code-on-CPU-1) · [AMD XAPP1079](https://docs.amd.com/api/khub/documents/cSlEmbHnTewcyMWcNwRj3w/content#page=5)

Advance an isolated UP boot. The staged DT uses `nosmp nr_cpus=1` and marks CPU1 disabled. In the exact exported ELF, `nosmp` at `0xc0b0ffc8` zeros the maximum-CPU startup value. This suppresses Linux secondary startup for the first witness. It does not constrain an already running CPU1. The pinned Zynq SMP implementation otherwise stops the secondary, writes a trampoline at physical zero, and starts it again. Keep that path out of this witness. [Pinned AMD Linux SMP implementation](https://raw.githubusercontent.com/Xilinx/linux-xlnx/31626ef92ff11f9d3dee01926720572666fcc65a/arch/arm/mach-zynq/platsmp.c)

The next review gate is **CPU1-only containment and CPU0 entry cleanup**, with Komma handling physical execution separately. The exact PS control for the containment proposal is SLCR `A9_CPU_RST_CTRL` at `0xf8000244`, CPU1 reset bit 1 and CPU1 clock-stop bit 5. The linked Linux `zynq_slcr_cpu_stop` also isolates these bits for CPU1. A later guarded procedure would establish the applicability of the cold BootROM path and absence of another CPU1 user or outstanding transactions, preserve CPU0 and `PERI_RST`, assert only CPU1 reset and then stop only its clock, and prove the resulting control-state readback. This review does not supply an executable reset command because CPU1 activity and transaction quiescence have not been independently established. Keep the existing stock cold-power rollback available. [AMD UG585 register fields](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Register-A9_CPU_RST_CTRL-Details) · [AMD UG585 reset sequence](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Reset-Functionality) · [Run-27 stock rollback](../20261204-v06-08-ram-board-preflight/summary.md)

CPU0 remains halted before the FSBL cache/MMU cleanup, in ARM System mode with IRQ unmasked and SCTLR M=1. The direct entry contract requires SVC with IRQ/FIQ masked, MMU and D-cache off, quiescent DMA masters, `r0=0`, `r1=0xffffffff` for the DT-only path and `r2` pointing to the exact prepared DT. A later first transition must bound and verify its own fetch/translation context and reach a separately observable stop before Linux entry. Do not treat the present breakpoint, or the bare FSBL WFE tail, as that transition. Verify watchdog and DMA quiescence and the full advertised RAM bank before any payload transfer. The earlier check-03 DEVCFG/FPGA reset-control writes remain outside the PS-only first witness. [ARM Linux 6.12 boot contract](https://docs.kernel.org/6.12/arch/arm/booting.html) · [FSBL and U-Boot instruction audit](../20261204-v06-08-ram-entry-gate/summary.md)

## Concrete offline bundle

`build/w0-direct-up-review` contains the exact run-28 zImage and inert initrd, a derived DTB, and a manifest marked `OFFLINE_LAYOUT_ONLY_NOT_AUTHORIZED_FOR_LOAD`. The kernel has `CONFIG_ARM_PATCH_PHYS_VIRT=y`. The reviewed variant advertises only `[0x08000000,0x10000000)`, a single 128 MiB bank starting at the wrapper's 128 MiB aligned window, avoiding the low aliases and keeping each payload within its declared RAM. The zImage is 33 MiB above the bank start. This is a chosen **offline geometry**, not a runtime occupancy finding. The entire offered bank must be qualified because Linux can allocate beyond the static payload intervals.

| Proposed use | Half-open physical interval |
|---|---|
| Wrapper page tables | `[0x08004000,0x08008000)` |
| Kernel output and BSS | `[0x08008000,0x08c64710)` |
| zImage, stack/workspace and guard | `[0x0a100000,0x0a5eace8)` |
| Exact derived DTB | `[0x0b000000,0x0b003905)` |
| Exact inert initrd | `[0x0b010000,0x0b010238)` |

The new DTB SHA-256 is `2940b2d82fff83d55ecf5f9a15dd17d4e519fef5b8726c2404effc550bd2fe97`. Its semantic delta is limited to the memory bank, CPU1 status and `/chosen` UP arguments and initrd bounds. W0, PL330, storage and networking retain their disabled properties. The range checker rejects self-copy and overlapping wrapper/table/output/DT/initrd extents. It cannot certify quiescence or memory ownership. The original FIT and its DT remain unchanged. [Artifact hashes](artifacts.sha256)

```powershell
python -B scripts/verification/stage_w0_direct_up_review.py `
  build/ffn3-builtin-ram-linux-02/fit-review build/w0-direct-up-review
python -B tests/dma/board/test_w0_direct_up_review.py -v
python -B tests/dma/board/test_w0_direct_ram_entry.py -v
python -B tests/dma/board/test_w0_ram_maintenance.py -q
```

Use a fresh output directory for a repeat. The two real-payload tests, six interval/guard tests, and ten maintenance-policy tests passed. Recompiling the original preflight DT reproduced its original hash. The configured GPT-6 Luna High verifier independently checked the AMD wait and mailbox contract. No board, USB or serial operation, VM startup, kernel rebuild, SD write, or owner admission occurred.
