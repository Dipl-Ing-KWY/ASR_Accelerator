# V06-08 inert RAM maintenance proposal

The proposal consists of ARM PID 1 source and a Linux input DT policy. The historical initrd and DT remain unselected. No PID 1 binary, initrd, DTB or FIT was built or selected. The host checks cover source and synthetic in-memory tree changes. Runtime behavior remains unverified.

## PID 1 and pinned ABI

The 31626ef9 Linux archive contains resolved config SHA-256 `6fe50c79f6ec5d64d30f89e0c7990d3e176bfdf62f9d9ba2bb3dac0053ff7fcb`. It enables little-endian ARMv7, AEABI, 4 KiB pages, ELF, external initrd, gzip, TTY and the Xilinx PS UART console and early console. OABI compatibility is off and the embedded initramfs source and built-in command line are empty. The archived toolchain is ARM GCC 13.4.0, target `arm-amd-linux-gnueabi`, with GNU binutils 2.42.0.20240723.

The [source](../../../tests/dma/board/w0_ram_maintenance/init.S) uses ARM-state EABI directly. It gets stdout flags, adds `O_NONBLOCK`, attempts one 15-byte `ASR PID1 ready` line and then sleeps in `pause`. If either flag operation fails it skips the line. A failed or partial write is never retried. The bound is one userspace write attempt and 15 bytes. Serial driver latency and successful console delivery require a later witness. The source has no device open, mount, process creation, startup script, networking or storage operation. Idle depends on the pinned `pause` syscall sleeping normally. The Linux init path must supply fd 1 on the intended console. `F_SETFL` affects the shared open-file description where Linux gives the initial fds aliases of it.

For assembly acceptance, use the pinned toolchain for a static, freestanding, non-PIE ARM32 executable with entry `_start`. Check ELF32 little-endian ARM EABI and ARM-state entry, executable load segment, no interpreter, dynamic dependencies, unresolved symbols, runtime relocations or executable stack. Inspect disassembly for only EABI `fcntl`, `write` and `pause` and confirm both flag-failure paths skip the write. A future initramfs manifest must have an executable root `/init`, the minimal directory structure and the intended `/dev/console` character node (5:1). It must exclude shell and fallback init binaries, modules, scripts and services. The effective command line must select `rdinit=/init` and the console. Failed exec or a missing witness keeps the test blocked.

## Linux input DT

The proposal uses the hash-verified historical **input** DT solely as the property and topology reference. The checker allows only exact masks and chosen edits. For every path it preserves the compatible strings, addresses, PHYs, clock and interrupt relationships, phandles, memory nodes and other reference data unless the following policy explicitly changes it. Missing or extra paths, altered properties, unknown reservations and unknown devices fail review.

| Area | Proposed policy |
| --- | --- |
| Essential PS | Keep CPU nodes and CPU supply, memory description, AXI container, GIC, PL310 cache, four timer nodes, UART0, SLCR and its clock/reset/pinctrl providers. Preserve UART0's interrupt and clocks and the `serial0` alias. |
| W0 and DMA | Keep the exact disabled matrix node and its register and interrupt description for the static audit. Preserve the level-high W0 IRQ mapping and require the separately reviewed `IRQF_NO_AUTOEN` owner path. Mask PL330 in DT and keep W0 unavailable. This is a DT and driver audit. Hardware IRQ and DMA state need separate evidence. |
| Media, networking and other peripherals | Mask MMC0 and MMC1, both GEMs, USB, SPI/QSPI, I²C, CAN and PL353 children. Also mask unused FPGA, devcfg, GPIO, XADC, eFuse device, watchdog, DDRC EDAC, SRAM device, PMU and trace nodes. The generated list is in [policy inventory](policy-inventory.json). |
| Chosen and reservations | Set only `stdout-path=serial0:115200n8` and `bootargs=console=ttyPS0,115200 earlycon rdinit=/init ip=off`. Exclude the historical `root=/dev/ram0 rw`, initrd start/end, bootloader metadata and the old initrd header reservation `[0x2f12c000,0x2ffff514)`. This input proposal carries no pool or reserved-memory node. If the proposed firmware needs another reservation, audit and revise the reference contract before accepting it. Verify the final FDT after bootloader fixups with the actual new initrd interval. |
| Clock and masks | Preserve the verified PS controller inputs, including `ps-clk-frequency=33333333` and `fclk-enable=1` for FCLK0 only. Preserve the linked read-only PS SLCR clock witness and disabled W0 resource audit. Confirm the parent, divider, lock, bypass, gate and CCF behavior on the intended flow. The mask is a clock-driver input. It supplies neither a rate measurement nor proof that early clock setup leaves the gate unchanged. |

The Linux input DT, U-Boot control FDT and final Linux FDT remain distinct. The exact proposed input has no predetermined physical placement. The final tree must carry the actual boot-time initrd and reservation values only after the staging and overlap review.

## Before PID 1

The archived `drivers/of/platform.c` checks `of_device_is_available()` before both platform and AMBA device creation. That covers DT population of masked devices such as PL330 and the GEMs. It does not cover platform code that acts independently of OF population. The linked `System.map` still has PL330, MACB, Zynq QSPI, pinctrl, watchdog and Synopsys EDAC paths, Zynq timer/IRQ/SLCR/eFuse/PM setup, `zynq_cpuidle_probe`, the two static audit initcalls, `ip_auto_config` and late clock cleanup. Early infrastructure can touch PS registers before userspace. A disabled eFuse device node, for example, supplies no guarantee about the separately linked early eFuse path.

The pinned config already excludes MMC, MTD, FPGA, modules, OF overlays and `/dev/mem`. It still enables PL330, MACB, USB, NET and IPv4 autoconfiguration, including DHCP/BOOTP/RARP and NFS-root support. The proposal combines DT interface masks with `ip=off`. The current config is an ABI reference and a candidate only after an exact early-init audit. If that audit cannot exclude an unwanted path, cut the relevant built-in in a separately reviewed kernel config and verify the resolved symbols and new ELF. Removing the networking stack or PL330/Synopsys EDAC drivers altogether requires such a rebuild. Zynq cpuidle and PM must be reviewed against the DDRC mask and idle behavior, or disabled in a replacement config. Confirm that the handoff does not leave a running watchdog which Linux would then leave unmanaged. Generic status masking and PID 1 source cannot supply these facts.

The linked resource audit reserves an MMIO range without reading or writing PL. Its IRQ request uses `IRQF_NO_AUTOEN`. Retain that guard and confirm the inherited W0/PL330 idle and IRQ state separately. The clock witness logs a nominal condition before PID 1. Its return code and the `ASR PID1 ready` marker supply distinct evidence. Require both the resource/clock observations and a clean early driver audit for any later admission.

## Exact next acceptance

Authorize a separately bounded ARM cross-build and early-init review for this source pair. Require the exact ELF and console/PID 1 contract, matching Linux config and linked initcall evidence, pinned reference plus candidate DT property checks, and an inert initramfs inventory before selecting any payload. A later boot proposal also needs a hash-bound command sequence, effective DT and verified physical write intervals. The historical files remain review references.

```powershell
python -B scripts/verification/w0_ram_maintenance_policy.py ../target-linux-evidence/effective-maintenance.dtb
python -B tests/dma/board/test_w0_ram_maintenance.py -v
```

The local GPT-6.2 Sol Medium supervisor used separate GPT-6 Luna High `asr_implement` and `asr_verify` roles. All ten host tests passed. Deferred checks cover assembly and ELF inspection, exact early-init behavior, effective DT and initramfs acceptance, and any runtime evidence. [Host results](host.log)
