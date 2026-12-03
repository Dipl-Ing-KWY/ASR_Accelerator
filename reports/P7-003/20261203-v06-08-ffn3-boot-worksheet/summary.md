# V06-08 proposed no-media boot provenance

**BLOCKED.** The exact replacement kernel is available and hash-bound. The scoped inventory supplies no paired prospective U-Boot/FIT/DT/initrd set and no approved placement context. All 12 prospective physical intervals remain null. The architectural DDR-only range remains a design constraint. This slice assigns no allocator address.

The [worksheet](worksheet.json) verifies the pinned ARM archive and its completion marker, hashes the replacement members, and parses the default configuration of the hash-pinned older FIT. It verifies the SHA-256 nodes of its selected inline kernel, FDT and ramdisk. The older FIT selects kernel `fa3fe00edffa11d9d007430c1282bc5fae1c8e0fb905a8ff95610485d8257cd8`. The replacement zImage is `88616c07df080da9d1e742945b6c1142302480687a98b9e3b9142207880363e8`. The older handoff scripts and UART log establish historical context only. [Historical boot placement](../20261203-v06-08-ffn3-placement-provenance/summary.md)

## What can be recovered

| Input | Existing evidence and recovery boundary |
| --- | --- |
| U-Boot ELF and map | The no-media flat binary in `asr-w0-clock100-ram-final` contains the banner `U-Boot 2025.01 (Dec 03 2026 - 14:04:00 +0000)`. The nearby p0 `u-boot.elf` reports `2025.01-g5e0d8abc7e09 (Nov 12 2025 - 07:44:59 +0000)`. Its matching entry address and leading bytes do not establish pairing. No exact no-media ELF/map was located. Recover a retained pair and its original build recipe offline if available, and reproduce the flat binary hash. If absent, a deliberate offline rebuild and a newly reviewed binary identity require authorization. |
| Script and environment | The literal historical directory has the prior RAM staging Tcl and UART `bootm` sequence, including FDT/initrd limits. These inputs are readable and bound in the worksheet. The prospective script and environment still need an explicit selection of load/entry addresses, boot arguments, relocation limits and execution mode. |
| FIT and initrd | The older default FIT's 15,545,620-byte ramdisk is recoverable byte-for-byte, SHA-256 `fad2178aaf1ea7540d273c76bb0888ba765f1753fbcb19b7a8f2ac5075333bcd`. The p0 maintenance FIT is a third, distinct artifact. Neither supplies a configuration selecting the replacement zImage. Selecting a ramdisk and creating a replacement FIT require deliberate authorization. |
| Input and effective FDT | The sibling `effective-maintenance.dtb` matches the older FIT's 14,256-byte inline FDT. Its name does not bind it to the final working FDT after bootloader fixups. The p0 `system.dtb` has different bytes. Recoverable historical FDT inputs still need an explicit replacement selection and a bounds audit of working copies and fixups. |
| XSA and routed inputs | The pinned 100 MHz XSA, generated HWH, exported routed BD Tcl and DCP exist and are hash-inventoried. They establish the prior zero-offset HP0 mapping and can be selected as design provenance. They do not establish which handoff is installed for a prospective boot or determine boot memory use. |

[Scoped inventory](scoped-inventory.txt) covers the exact related p0 and route-retry artifacts and the sibling DT, without using the VM or searching other systems.

## Interval worksheet

| Prospective intervals | Evidence needed to populate them |
| --- | --- |
| U-Boot staging, relocation, heap, stack and tables | Matched ELF/map and flat binary, exact staging command, relocation rules and bounded work areas for the chosen U-Boot environment. |
| FIT staging and zImage load | Approved FIT configuration and subimage hashes, staging and load/entry addresses, and whole occupied extents including padding or copies. |
| Wrapper image, self-copy, stack, heap and translation table | Exact execution PC/mode and FDT input; apply the disassembly-derived relocation branch, copy rounding, 64 KiB workspace and conditional translation-table rules from the pinned layout report. Linked sizes and offsets are already available. |
| Kernel output/BSS, initrd, FDT copies and Linux reservations | FDT-dependent decompression destination and full kernel early-write bounds, relocated initrd/FDT, final effective tree and early Linux reserved intervals. Include stack and unpack allocations where they affect the exclusion proof. |

[Pinned kernel layout](../20261203-v06-08-ffn3-kernel-layout/summary.md) supplies linked constraints for this exact zImage. It does not import historical addresses into the prospective worksheet.

## Reproduce

```powershell
python -B scripts/verification/w0_boot_worksheet.py ../target-linux-evidence/kernel-080da30-attempt1/evidence.tar.gz 'C:/Users/weiyi/AppData/Local/Temp/asr-w0-clock100-ram-final'
```

Exit 0 means the blocked diagnostic document was generated successfully. Digest, shape or selected-payload verification failure returns 2. There is no assembly or admission path.

The named Luna High inventory and independent verification roles worked locally. The three fixtures passed, and the real pinned inputs reproduced the same blocked worksheet with 12 null physical intervals. [Verification output](host-worksheet.log)

The next gate is to recover or deliberately authorize a verified U-Boot ELF/map pair, then bind the selected script/environment, FIT inputs and effective DT to the replacement kernel. Only then derive physical exclusions. A later boot or allocator admission remains a separate decision.
