# W0 Linux review slice

Baseline c874614. HOST DEV_DONE for the new terminal-snapshot policy. Probe/DT sources are review inputs. No target build or probe execution. The isolated review module has no START, mmap, allocation or ioctl entry. Its DT node defaults to disabled. The Kbuild object list gains only asr_matrix_w0_probe.o when ASR_W0_REVIEW=1.

The probe checks the translated 64 KiB window at 0x43c40000, frozen identity quartet, READY/no error/no pending transfers, GIC SPI31 level-high, and other available DT consumers on that SPI. It requests an exclusive disabled Linux IRQ using the platform IRQ mapping. The existing staging driver's coherent allocator and per-open handle lookup establish the source context, but its close path frees buffers; directly reusing that path for unresolved W0 transfers is unsafe. This slice does not expose those buffers.

Run from repository root:

```sh
cc -std=c11 -Wall -Wextra -Werror tests/dma/mock/w0_driver_retire.c -o /tmp/w0_driver_retire
/tmp/w0_driver_retire
```

The mock begins each job through the frozen handle resolver and checks the exact callback order, held references, duplicate/late IRQ and subsequent admission. Fourteen cases cover both nodes, no terminal snapshot on timeout, generation mismatch, pending writer, short reads, incomplete handler and failed CPU acquisition. The mock's IRQ and coherency indications are injected. The kernel probe never runs the retirement callbacks.

Before any active driver is enabled:

1. Obtain the configured ARM target output tree, matching generated headers and Module.symvers for Linux 6.12.40-xilinx-g31626ef92ff1. Archived config SHA-256 486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486. No matching symbol file found in /workspace. Build the isolated module with `make -C "$KDIR" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$PWD/ps/driver" ASR_W0_REVIEW=1 asr_matrix_w0_probe.ko`. Compile and apply the disabled overlay to a copy of the exact symbol-bearing target DTB offline. Inspect root cell widths, intc phandle, SPI31 exclusivity and routed XSA matches before enabling a review probe. Never combine the U3/M6 SPI31 owner and W0.
2. Implement per-device/per-open role-checked handles, sealed node-specific B, private A and C, DMA mask and lifetime refs independent of file close, unbind and module removal. Quarantine must retain the actual DMA device, mapping and backing. No object reuse or recovery on local reset. Exclude userspace raw physical addresses and mmap.
3. Implement the serialized IRQ snapshot/ACK with level deassertion and synchronize_irq in sleepable context without a lock needed by the handler; race timeout against terminal ownership exactly once. Confirm both directions, IRQ exit and absence of late DMA before dropping any ref. Synchronize streaming mappings for device/CPU by direction, or verify coherent allocation and required ordering barriers with this device. Only then transfer private C to the owner. Current callbacks are an offline seam. Real target IRQ/cache, close/remove, BOARD and PERF remain blocked.

[Offline PetaLinux input recovery, deterministic kit and DT conflict tests](offline-pack.md)
