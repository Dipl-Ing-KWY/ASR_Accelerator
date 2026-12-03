# V06-08 pinned ARM build interval evidence

The read-only sibling export `kernel-080da30-attempt1/evidence.tar.gz` is 24,971,569 bytes and has SHA-256 `26aaf2a8f37ff27d57b6f60dddf9368b21cf7778236777239cd3e415e74df8b0`. The archive contains the `REVIEW_ONLY evidence verified` completion marker. All 25 entries in its inner hash list passed. The repository config checker accepted the resolved config with SHA-256 `6fe50c79f6ec5d64d30f89e0c7990d3e176bfdf62f9d9ba2bb3dac0053ff7fcb`. Toolchain evidence identifies Linux `31626ef92ff11f9d3dee01926720572666fcc65a`, ARM GCC 13.4.0 and jobs=2. Binaries remain in ignored scratch.

The [binary extractor](../../../scripts/verification/elf_load_evidence.py) read the pinned archive directly and produced [linked intervals and per-artifact hashes](intervals.json). The wrapper gzip stream inflated byte-for-byte to the exported Image and its trailer size matched. The Luna High implementation and independent verification roles ran separately. Six tests passed, including comparisons of both target ELFs against their hash-verified readelf captures and rejection of malformed and mismatched input. [Archive verification](archive-check.log) · [Test output](host-elf.log)

```text
python -B scripts/verification/elf_load_evidence.py ../target-linux-evidence/kernel-080da30-attempt1/evidence.tar.gz
python -B tests/dma/board/test_w0_elf_load_evidence.py -v
```

For the two real-artifact fixture comparisons, use the already verified extraction at `build/host/w0-kernel-080da30/evidence`. The fixture reports those checks as skipped when the extraction is absent.

## What the linked files establish

All intervals are half-open. The ELF program headers record linked virtual and load-address fields. Even a field named `p_paddr` in these files does not establish a physical RAM destination on Zynq. The kernel enters at linked `0xc0008000`, and the wrapper is linked at zero. Kernel text begins at `_stext=0xc0100000`, with `_etext=0xc0900000`. Init spans `[0xc0c00000,0xc0d00000)`, data starts at `0xc0d00000`, and `_edata=__bss_start=0xc0d44760`. BSS ends at `0xc0d6ad50`. The vectors' VMA and load-address fields differ. Preserve each segment individually and include zero-filled memory tails in overlap review.

The raw Image is `0xd3c760` bytes. The zImage is `0x517cd0` bytes. The wrapper's linked load memory ends at `0x518ce8`, including BSS `[0x517cd0,0x517ce8)`. The wrapper gzip input starts at `0x66d6` and ends at `0x517c97`. The wrapper also carries a separate kernel BSS size symbol `0x265f0`. Together, the image and BSS imply an offset envelope `[0,0xd62d50)` relative to the decompressed kernel entry, conditional on the matching linear load. This envelope excludes earlier page tables, wrapper writes and later early allocations.

## Wrapper placement conditions

These are static constraints from the archived wrapper disassembly. Keep them conditional until the prospective execution inputs are pinned.

- Instructions at offsets `0xa0–0xbc` mask the executing PC with `0xf8000000`, call `fdt_check_mem_start` with the boot FDT pointer, and add `0x8000` to obtain the tentative decompression entry. Resolved Kconfig enables `AUTO_ZRELADDR` and GZIP and disables appended DT. The historical FIT copy to `0x00200000` and historical FDT pointer describe the older boot. They supply neither the proposed entry PC nor the FDT-dependent result of this wrapper.
- The literal at `LC1=0x2b0` makes initial/restart SP equal to the executing image base plus `0x518ce8` before any relocation delta. The linked `.stack` is a descending 4 KiB slot `[0x517ce8,0x518ce8)`. The wrapper passes `[SP,SP+0x10000)` to `decompress_kernel` as its workspace. The overlap check also includes `0x4000` at offset `0x120`. This extra guard is separate from the heap. When the MMU setup path is taken it writes a 16 KiB table starting at `align_down(D-0x4000,0x4000)`, as shown at `0x35c–0x380`. The linked slot alone does not prove a bound on actual stack use.
- If the overlap tests at `0x124–0x138` take the relocation path, the wrapper copies back-to-front in 32-byte blocks. The source copy begins at executing base plus `0xc0` and ends at the 32-byte-rounded boundary derived from `_edata`. Its target starts at `align_down(D + I + 0x900, 0x100)` for the computed destination `D` and trailer-derived inflated size `I`. The restart address and subsequent stack/workspace shift by the copy delta. Reserve both original and relocated writes, including wrapper BSS zeroing and any copy rounding. Review the conditional cache and execution-mode paths with the actual entry and FDT before promoting these formulas into physical intervals.

## Coherent pool review

The resolved config enables the declared coherent pool API. The supplied exact `kernel/dma/mapping.c` checks the device coherent pool before the generic DMA allocation path. This precedence does not prove that the pool is attached to the intended never-bound device. The reserved-memory initializer can hide an assignment `-EBUSY`; verify the resulting attached pool object is the exact expected object, with its expected CPU mapping, physical span, device DMA base and initial bitmap. An initialization return code cannot substitute for that identity check. The supplied source subsets omit `kernel/dma/coherent.c` and `drivers/of/of_reserved_mem.c`. The specific initializer and bitmap paths still require those files at the pinned revision before a runtime adapter is considered.

For the fixed 167,936-byte arena, 4 KiB pages give 41 requested pages and `get_order(size)=6` gives 64 bitmap pages, or `0x40000` bytes. Given an independently verified translated pool DMA base `B` and allocation page index `i`, require the exact returned handle `H = B + i*4096`. Prove both the logical transfer interval `[H,H+0x29000)` and the full reserved extent `[H,H+0x40000)` with overflow-safe arithmetic, matching inverse translation to the exact CPU-physical pages. Check alignment, membership, exclusivity and mask/aperture for the entire rounded extent. This is a symbolic contract with no selected address. A missing, wrong or exhausted pool must stop the operation before any generic allocator fallback.

OFFLINE must retain the pool object, bitmap allocation, backing and DMA device for the boot lifetime. Detach must have no path to free the allocation or release its pool while a write may be outstanding. A future proved drain may authorize one release, with the original coherent allocation arguments, while the same pool is still attached. Require a separate drain or reset witness before warm reboot can reuse the backing. A new bitmap in a new kernel cannot prove the previous writer stopped. No runtime owner or allocator behavior was implemented or tested here.

## Remaining gate

Bind the proposed U-Boot ELF/map and script/environment, selected FIT and external payloads, and effective replacement FDT to fresh hashes. Establish the proposed load and execution context, decode the wrapper/FDT branch and its physical write bounds, and close bootloader relocation, stack, initrd/FDT copies and Linux reservation overlaps. Export the pinned coherent attachment/allocation sources and verify exact pool attachment, exclusivity and no fallback. Until then there is no chosen pool, boot readiness or allocator admission.
