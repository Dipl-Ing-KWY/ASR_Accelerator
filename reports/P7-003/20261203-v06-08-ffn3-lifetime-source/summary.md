# V06-08 fixed FFN3 allocation-only gate

**BLOCKED before kernel implementation.** The supplied target source confirms why holding references across platform unbind cannot preserve DMA configuration. It does not establish a permanent DMA identity for the W0 HP0 master. No owner code, DT or build defaults changed.

Reviewed against ASR commit `0363431c8eb7883c2de71ef0fceb720e2470cfb2`, the [previous lifetime scope](../20261203-v06-08-issue20-local/ffn3-lifetime.md), and the supplied linux-xlnx `31626ef92ff11f9d3dee01926720572666fcc65a` source subset. The archive SHA-256 matched `cc6d2e214ee1d4be85f76a7f8890270b43d54bbd9a62ec2ca827058851db286a` before extraction into ignored `build/host/w0-target-kernel-review`. Source paths and line numbers below refer to that extraction.

## What the pinned source establishes

| Area | Source and conclusion |
| --- | --- |
| Driver binding | `drivers/base/dd.c:639` configures DMA through the bus during probe. Failed probe (`:719–723`) and driver release (`:1272–1277`) call the applicable bus cleanup followed by `device_unbind_cleanup()`. That function (`:547–559`) releases devres, tears down DMA ops, frees the DMA range map and clears driver state. Retaining a device object or using unmanaged allocation through that object does not preserve this configuration. |
| Device tree | `drivers/of/platform.c:171–187` skips registration for an unavailable node. The tracked W0 matrix node is disabled. The OF reconfiguration removal path (`:760–777`) destroys a populated platform device. The archived production config enables dynamic OF, overlays and OF configfs. The final private kernel configuration has not been verified. |
| IRQ | `kernel/irq/manage.c:1617–1648` rejects a second action when the new request is exclusive. The first action with `IRQF_NO_AUTOEN` skips startup and sets the disable depth to one (`:1782–1794`). This supports a future plain IRQ action with a permanent cookie. It does not establish physical input deassertion or clear pending state. `synchronize_irq()` waits for handlers and can account for pending-at-chip state where supported (`:111–143`), while mover and interconnect retirement need separate evidence. |
| DMA allocation | `kernel/dma/mapping.c:591–620` chooses DMA allocation using the device's coherent pool, DMA ops and direct/IOMMU state. For the noncoherent direct path, `kernel/dma/direct.c:207–226` calls `arch_dma_alloc()` when `CONFIG_ARCH_HAS_DMA_ALLOC` is set and SWIOTLB is not used. The pinned production config sets that symbol. `scripts/build/build_navigator_w0.tcl:123` proves a 1 GiB HP0 bus aperture, while the Linux RAM translation and cache mapping for a permanent DMA device remain unverified. |

The static resource audit reserves SPI31 without devres and allocates no DMA arena. The existing coherent adapter takes a caller-provided device and keeps backing in caller-owned state. Combining those paths would still leave the DMA identity and mapping lifetime unproved after OFFLINE. The archive omits the ARM allocation backend, OF DMA configuration and address translation, device registration and platform bus implementation. The exact effective maintenance DT and private resolved config are also absent. A DMA mask and bus address under `0x40000000` alone cannot distinguish authorized RAM from an offset, alias, or reserved portion of the aperture.

## Verification and next gate

The independent review reached the same blocker. The existing `bash scripts/verification/run_w0_fixed_smoke.sh` replay passed with the real FFN3 fixture hashes and matched all 6,144 output words. It exercised one modeled publication, quarantine on withheld B response, missing IRQ exit and corrupt C, and denial of retries. The only portability shim supplied the fixed-width UAPI data types for MinGW, with an empty ioctl include because the replay does not expand ioctl macros. The result is a host policy check. Permanent Linux DMA and IRQ ownership remain untested. [Replay log](host-replay.log)

The next offline slice needs the same revision's `arch/arm/mm/dma-mapping.c` and DMA headers, `drivers/of/{device,address}.c`, `drivers/base/{core,platform}.c`, and the hash-bound maintenance DT, HP0-to-RAM ranges and final private config. Use those inputs to choose a permanent DMA device outside any removable binding. Only then add an allocation-only test of rollback before seal, second-owner rejection, and OFFLINE retention of the device, arena and exclusive initially disabled IRQ.

ARM compilation of this slice is deferred. The exact ARM W=1 MODPOST pass reported by the operator applies to the earlier clock module, which the operator reported was never loaded. The VM was already off and stayed off. The fixed INT8 OUT/FFN3 100 MHz scope, legacy default, and V06-07, performance and release gates are unchanged.

The supervisor used the requested role assignment without a separate runtime identity query. Named `asr_implement` and `asr_verify` roles were dispatched using `collaboration.spawn_agent`. Each declares `gpt-6-luna` High. The review used the supplied archive and repository only.
