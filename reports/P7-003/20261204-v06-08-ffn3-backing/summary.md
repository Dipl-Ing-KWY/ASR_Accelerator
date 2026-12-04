# V06-08 dedicated FFN3 backing admission

Baseline `2d032518d91cc495f5442951666aa72dadeb0e72`. This slice adds the prerequisite backing provider guard to the existing C submit core boundary. The owner must supply the named, resolved and enabled pool, independent boot attestation, physical DDR bounds, HP0 aperture, and translation geometry. Region placement is supplied by the eventual owner.

The local pinned source archive at Linux `31626ef92ff11f9d3dee01926720572666fcc65a` supplies `kernel/dma/mapping.c`. At lines 607–615, `dma_alloc_attrs()` proceeds to the generic path when the dedicated coherent helper declines the request. The provider seam therefore takes a dedicated-only allocator operation and requires attached-pool identity and translated allocation evidence. An attach return of zero alone cannot qualify backing. The two local source subsets omit `drivers/of/of_reserved_mem.c` and `kernel/dma/coherent.c`. The user-provided findings from those files constrain this design and are still prerequisites for the eventual Linux hook.

For the fixed INT8 FFN3 layout, A, B and C occupy 20,480, 122,880 and 24,576 bytes. The logical arena is 167,936 bytes and spans 41 pages at 4 KiB. The declared coherent bitmap order occupies 64 pages, or 262,144 bytes. Admission checks both address domains and the full order-rounded reservation. Tests use synthetic inputs and drive the actual submit core admission callbacks. The read-only probe and default build remain as shipped. The new Kbuild entry is a compile-only object target.

The guard checks the exact attached pool before and after the dedicated allocator call. It checks CPU, DDR physical and HP0 DMA addresses against their attested pool bases and the returned bitmap offset. It also checks each fixed transfer span. Admission seals the backing to the exact permanent owner identity. It exposes no release operation. A failure once attach begins quarantines the lease, including any allocation returned on an uncertain path.

## Reproduce

Run from the isolated checkout with a fresh ignored output directory.

```powershell
$cc = 'D:/Github_Project/ASR_Accelerator/build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang.exe'
$arm = 'D:/vivado/2025.2/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-gcc.exe'
python -B scripts/verification/run_ffn3_submit_core.py --backing --cc $cc --arm-cc $arm --out build/ffn3-backing-final
if ($LASTEXITCODE -ne 0) { throw 'FFN3 dedicated backing verification failed' }
```

The HOST suite accepted a synthetic dedicated allocation with a nonidentity physical-to-DMA translation and passed its sealed A/B/C spans through the existing submit core. Disabled-node, zero-return without attachment, foreign and changed pool identities, oversized rounded allocation and wrong translated offset were among 12 rejection cases. None reached mock START or C publication. The original submit-core HOST suite also passed its 25 fault cases and consume-failure regression.

```text
PASS W0 fixed backing HOST: synthetic dedicated pool provision and real submit-core transaction; 12 fail-closed provider cases; no fallback operation exists, no START or C publication on reject
PASS arm-amd-linux-gnueabi: submit-core compiled as Cortex-A9 ARMv7 EABI soft-float object
PASS arm-amd-linux-gnueabi: backing compiled as Cortex-A9 ARMv7 EABI soft-float object
```

The ARM pass used installed UAPI headers in a freestanding compile. Prepared kernel headers, configured Kbuild compilation and Linux runtime tests remain deferred. GPT-6.2 Sol Medium supervised separate GPT-6 Luna High implementation and independent HOST verification roles. [Compiler and object fingerprints](inputs.json)

## Minimum board-dependent evidence

- The functional boot binds the intended pool by name to the permanent owner and attests the exact enabled reservation, its attached coherent pool identity, and its exclusivity from all other allocators and consumers.
- The live DDR/HP0 mapping proves both ends of that pool and of the complete order-rounded reservation, with the expected offset, page size and device DMA base. The owner supplies real dedicated allocator results and lifetime evidence across close, unbind and OFFLINE.
- The first authorized captured FFN3 job still needs live clock/ABI, a matching terminal, IRQ and DMA drain, CPU visibility, and 6,144 exact INT32 comparisons. [Previous submit-core evidence](../20261204-v06-08-ffn3-submit-core/summary.md)
