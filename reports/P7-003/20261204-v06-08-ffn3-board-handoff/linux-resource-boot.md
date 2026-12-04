# Non-submitting SMP observer build

The exact artifacts now have a [guarded one-entry run](linux-resource-launch.md). The build record below remains the artifact provenance.

Komma's saved cold verification passed all seven groups in one connection. I verified the two file hashes and reran only the saved-evidence parser. CPU0 is still reported halted at `0xe3c8` with the pinned PL configured and no Linux, SD or DMA in that session. The seven results are pre-Linux observations.

| File in `build/w0-board-batch-cold-20261204-234059825` | SHA-256 |
| --- | --- |
| `receipt.json` | `3d8d7767d0624defe9f4e90155603a7991a115bab86760a278024bf256195afd` |
| `raw.log` | `6151a8d20b9c753927bd5e315bd0cd8800622da8f4e103d03991cebe5cff3354` |

## Actual build and staged artifacts

The host lacked the prepared private module interface. The existing `Navigator-PetaLinux-2025.2` local guest supplied the original build. The runner verified Linux `31626ef92ff11f9d3dee01926720572666fcc65a`, its source tree, private resolved `.config`, linked `vmlinux`, zImage and release `6.12.40-xilinx-g31626ef92ff1`. It used the original `arm-amd-linux-gnueabi-gcc` 13.4.0. No kernel compilation or relink ran. The matching files and original interfaces also passed the post-build hash checks. No Vivado process was present at VM startup, and each attempt ended in graceful `poweroff`. An independent final `VBoxManage showvminfo` also reported `VMState="poweroff"`.

The first compile required `linux/interrupt.h`, and the first MODPOST trial required the module description. The initial warning-free link used the inherited stock `Module.symvers`; the exact CRC check rejected `of_find_compatible_node`. A subsequent attempt to override the MODPOST input stopped before building. The passing `abi05` attempt copied the prepared headers and tools into scratch and supplied the private linked `vmlinux.symvers` as its `Module.symvers`. `W=1` CC, MODPOST and LD passed, and all 26 ARM module CRC records matched the private linked exports. The module was never loaded.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `build/w0-resource-observer-abi05/evidence.tar.gz` | | `cc48176b1ad273aeea48543a92622c495f7acc0ba55887a8a4664d7f86006aed` |
| `w0_resource_observer.ko` in archive | 9600 | `009f6d626e12e477171cb0ee259ef7821a888c492cdf92fd2dd5c647c18f2f9a` |
| `zImage` | 5070032 | `8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59` |
| `resource-observe.dtb` | 14826 | `fac3f7bd6121544cd334eca4337f6e2e35f7c5b9099ae1cc44537d4723c6b575` |
| `initrd.cpio.gz` | 6501 | `1913d692faa4331bd7787f9f00ecbda0e685c034897776acddfb2f208d43afda` |
| `init.arm` | 5160 | `954b11a803e127f4ab0e875cb8b2bdd50e372e392a6f8799961e2846a2bd3825` |
| `manifest.json` | | `4db8207d9b96c82b1bc70d5723120add1c32cef9a513cedbb2daf5d3d3b9ee00` |

The staged files are in `build/w0-resource-boot-final-01`. A repeat stage produced an identical manifest and payload hashes. Windows bsdtar independently listed the six inert archive entries and extracted the exact ARM PID 1 and observer bytes. The PID 1 has separate RX and RW segments, nonexecutable stack and no interpreter. It keeps the existing dual-core affinity checks, hashes `/sys/firmware/fdt`, invokes `finit_module` once for the packaged observer, confirms the owner endpoint is absent and reports `/proc/iomem`. The observer prints Linux CCF and nominal PS clock, mapped but disabled GIC IRQ with no action, and the registered pool. Nothing in that observation requests an IRQ handler, attaches the pool, writes W0 or starts DMA.

The static placement check retained the no-self-copy zImage path. Table and Image/BSS occupy `[0x08004000,0x08c64710)`, wrapper and workspace `[0x0a100000,0x0a5eace8)`, final FDT `[0x0b000000,0x0b0039ea)`, and initrd `[0x0b010000,0x0b011965)`. The observation reservation `[0x0ffc0000,0x10000000)` remains disjoint. The existing disabled media/DMA/network DT policy and the built-in zero seed are retained.

## Reproduce and review one captured boot

```powershell
$arm = 'D:/vivado/2025.2/Vivado/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-'
D:/Python/python.exe -B scripts/verification/stage_w0_resource_boot.py build/w0-resource-observer-abi05/evidence.tar.gz build/w0-resource-boot-repeat --cross-prefix $arm
D:/Python/python.exe -B tests/dma/board/test_w0_resource_boot.py -v
D:/Python/python.exe -B scripts/verification/run_w0_board_batch.py evidence build/w0-resource-saved-repeat
```

The next operator gate is to bind these three exact bytes and extents into a separately reviewed copy of the scoped staged PA loader, including the final DT filename and digest. The old diagnostic loader still rejects the new bytes. Keep the existing fresh cold-session quiescence and guarded CPU0-only FSBL tail checks, full PA readbacks, and Linux-managed CPU1 start. Do not restart or reprogram PL for that step. This work does not run or authorize the loader. After an independently authorized resource-only boot, give the complete UART file from that boot to the consolidated parser.

```powershell
D:/Python/python.exe -B scripts/verification/run_w0_board_batch.py resources build/w0-resource-live-review --resource-bundle build/w0-resource-boot-final-01 --uart-log $capturedUart
```

The parser checks both cores, raw FDT SHA and owner absence before issuing separate CCF, IRQ and DDR results. The pool check requires the matching kernel no-map/initialization lines, System RAM exclusion and disjoint CMA. Named `--group` rechecks still enforce the complete same-boot prerequisites. HOST fixture coverage includes wrong FDT, wrong hardware IRQ, last-byte System RAM overlap and CMA overlap. The `evidence` mode passed five saved checks and skipped same-boot Linux observations and DMA. No board, debugger, UART receiver, SD or physical IRQ/DMA operation ran in this turn.
