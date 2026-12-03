# V06-08 historical boot placement and DDR provenance

The local artifacts corroborate the W0 HP0 route and establish several occupied ranges for the recorded JTAG RAM boot. An independently established HP0 DDR-only interval and the occupied ranges of the replacement boot are still missing. The pool remains unplaced. No schema-1 placement plan or diagnostic placement output was generated.

## Address evidence

The earlier pinned route checkpoint SHA-256 `c41c8eae…791b` matches the on-disk route-retry checkpoint. Its exported BD assigns both W0 DataMover masters offset zero and a 1 GiB window on `ps7/S_AXI_HP0/HP0_DDR_LOWOCM`. The same two assignments appear in the XSA HWH, whose digest also matches the on-disk routed project HWH. The HWH sets the PS CPU-side DDR range to `[0x00100000,0x40000000)` and records `PCW_USE_HIGH_OCM=0`. The FSBL linker declares low OCM `[0,0x00030000)` and high OCM `[0xffff0000,0xfffffe00)`. Its ELF load extents are `[0,0x105ac)`, `[0x14000,0x1c4e0)` and `[0xffff0000,0xffffd400)`, with the last extent containing no file bytes.

Exclude `[0,0x00100000)` from DDR candidacy based on the configured PS DDR base, even though Linux described RAM starting at zero. High OCM is outside the routed HP0 aperture. The route and PS CPU parameters still leave the effective HP0 DDR-versus-LOWOCM decode and bank remap unverified. The recorded clock checks contain no OCM-bank or interconnect decode witness. Excluding the low segment eliminates a known ambiguity but does not independently prove a DDR-only allowlist for the rest. [File-derived facts](historical-images.json) · [Artifact hashes](source-hashes.txt)

## Recorded JTAG RAM boot

All intervals below are half-open. The first JTAG script halted at the FSBL handoff and stopped on its staged-header check. The separate resume transcript confirmed the staged headers before entering U-Boot. The subsequent UART log records the selected `audit` FIT configuration, successful subimage hash verification and the boot sequence. The whole FIT, flat U-Boot image and each inline FIT subimage were hashed from their on-disk bytes. [Artifact hashes](source-hashes.txt)

| Item | Recorded or file-derived extent |
| --- | --- |
| U-Boot staging | `[0x04000000,0x0405fbc0)`, including its control FDT at `[0x0405c490,0x0405fbc0)`. |
| FIT staging | `[0x08000000,0x093f033c)`. Inline zImage `[0x080000dc,0x08518fcc)`, FIT FDT `[0x085190b8,0x0851c868)`, ramdisk `[0x0851c938,0x093efe4c)`. |
| U-Boot relocation and runtime | LMB no-overwrite `[0x3db6b770,0x40000000)`. Reported relocation origin `0x3ff8f000`, control-FDT pointer `0x3eb6b790`, TLB base `0x3fff0000`, IRQ SP `0x3eb6b780`, SP start `0x3eb6b770`. These points are inside the observed LMB reservation. |
| Kernel image copy | `[0x00200000,0x00718ef0)` with entry at `0x00200000`, confirmed by final LMB. This is the ARM zImage copy. |
| Initrd | Original FIT FDT memreserve and LMB no-overwrite `[0x2f12c000,0x2ffff514)`. Actual relocated input `[0x1f12c000,0x1ffff514)`, confirmed by U-Boot and final working-FDT `/chosen` properties. |
| Working FDT copies | First logged copy `[0x1f125000,0x1f12b7b0)`. `bootm prep` reports `[0x1f11b000,0x1f1247b0)` with final working base `0x1f11b000`. The later LMB span at that base is `[0x1f11b000,0x1f11f000)`. Keep the broader logged copy span for historical exclusion. |
| Linux CMA | Historical default reservation `[0x3f000000,0x40000000)`. It belongs to the later Linux phase and overlaps the earlier U-Boot top reservation. The historical Linux log reports no reserved-memory DT node. |

The verified 14,256-byte DTB is the inline FIT payload. U-Boot changed the initrd addresses in its working copy, so the inline DTB digest does not identify a dump of the final memory-resident DT. The logs show the final pointer and chosen values, but do not supply a byte hash of that final blob.

The FIT calls the kernel payload uncompressed. The payload itself has an ARM zImage header and a complete gzip stream at file offset `0x66d6`. The audited stream inflates to 13,879,648 bytes. This does not locate the inflated image or bound decompressor self-relocation, scratch, kernel BSS/early reservations or initramfs unpack allocations. Linux reports aggregate memory use and freeing the initrd. That output does not provide missing physical intervals. The old ranges therefore cannot be treated as a complete exclusion map or reused as the replacement map.

## Reproduce and unblock

Run the file-only extractor from the checkout using the two named task directories. It rejects changed binaries, verifies the FIT payload digests, and independently reproduces the zImage stream size, FSBL load intervals and XSA address records. It does not execute the archived scripts or binaries. Existing synthetic suites were not rerun.

```powershell
python -B reports/P7-003/20261203-v06-08-ffn3-placement-provenance/read_historical_images.py `
  'C:/Users/weiyi/AppData/Local/Temp/asr-w0-clock100-ram-final' `
  'C:/Users/weiyi/AppData/Local/Temp/asr-w0-clock-p0'
```

For the next authorized offline export, bind a DDR-only HP0 decode and all OCM aliases to the exact PS handoff and the routed checkpoint. Include the SoC address decode or equivalent independent mapping evidence, the FSBL OCM bank-init record and any remaining mode-dependent exclusions. Bind the prospective private config, kernel ELF and map, zImage and compressed-wrapper symbols or audited write bounds, FIT, U-Boot ELF/map and script, initrd and DT to fresh hashes. Use those inputs to calculate a conservative exclusion set for load, relocation and decompression. If a separate boot witness becomes authorized, record final LMB, actual kernel/initrd/FDT placement, effective FDT bytes, and Linux early reserved ranges. Feed the existing schema only after the combined evidence places the whole arena in DDR and outside the prospective exclusion set. [Offline recipe](../20261203-v06-08-ffn3-pool-recipe/summary.md)

The two named Luna High reviewers independently checked the boot and mapping evidence. The VM stayed off and no target build or hardware access occurred.
