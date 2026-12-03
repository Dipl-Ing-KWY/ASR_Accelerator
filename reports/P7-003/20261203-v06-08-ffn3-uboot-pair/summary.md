# V06-08 rebuilt U-Boot evidence

The prospective no-media boot remains **BLOCKED**. The rebuilt U-Boot file pairing closes the ELF/map/flat provenance gap in the [previous worksheet](../20261203-v06-08-ffn3-boot-worksheet/summary.md). The new flat SHA-256 `df4d2968b41f9ea0166d4373d3239c80243d8eebeb1181c2f6e25d261fade169` differs from the hardware-witnessed historical `41151571b127ba3e559d709cc520e104a31a9fe5662834646a2c12ac0fc5186c`. The control FDT can be byte-identical while the executable differs. The new binary has no inherited boot witness.

The sibling archive SHA-256 is `ce9ebb41c4c1bd93248745deea3cb61ade3a19c7d2e0a3bfc64b549c24371122`. Its completion marker reads `REVIEW_ONLY` and the export names U-Boot revision `a09d2660433d3d1ade6a14a82b21a13c2bbb3821`. Its Kconfig diff changes Zynq's SPI/MTD selects to implies. The resolved config is the evidence for which drivers survived that change.

All 12 inner hashes passed. The linked intervals and pairing checks are recorded in [pairing.json](pairing.json). The appended control FDT hash is `be6f90025ee0de5a50e5753ad45c640feecb0827cf468c2d17b2a195688f9537`, also recorded for the historical binary's control FDT. [Archive verification](archive-check.log) · [Historical file-derived facts](../20261203-v06-08-ffn3-placement-provenance/historical-images.json)

## Address evidence

All intervals are half-open. The ARM ELF entry and the linked load origin are `0x04000000`. The one `PT_LOAD` covers linked `[0x04000000,0x0405cf68)` with equal file and memory sizes. The nodtb matches the ELF's file-backed allocated section bytes and fills 25 inter-section padding bytes with `0xff` where the ELF uses zero. The flat image equals nodtb plus its separately appended control FDT. The linked entry and byte count do not establish where a replacement script will stage or enter the image.

The link map places the image-copy portion at `[0x04000000,0x040542f0)`, the relocation records at `[0x040542f0,0x0405cf68)` and the linked BSS at `[0x040542f0,0x04060ea8)`. The BSS overlays the relocation records in the link layout and is outside the file-backed PT_LOAD section mapping. The flat image is `0x60698` bytes, with appended control FDT at offsets `[0x5cf68,0x60698)`. If staged at the linked origin, those appended bytes also lie within the linked BSS span. Check their consumption or relocation before BSS zeroing for the chosen flow. For a selected relocation base, the image and BSS witness must cover the corresponding offsets through `+0x60ea8`, with alignment and other reservations accounted for separately. The resolved config sizes are 20 MiB for normal malloc and 2 KiB for early malloc. Linked `reserve_uboot`, `reserve_malloc`, `reserve_fdt`, `reserve_stacks` and `relocate_code` confirm the relevant paths exist. These symbols and constants do not resolve the destination, actual early heap/stack, board/global data, TLB placement, final FDT padding or LMB reservations.

## Manual RAM boot config and write surfaces

The [config audit](config-audit.json) accepted the targeted manual controls. The config has a CLI, Linux FIT boot and FDT handling, full FIT checking, `BOOTDELAY=-1`, no automatic boot command and an environment backed by `NOWHERE`. MMC, MTD, SPI/DM SPI flash, networking, USB, PCI and the checked persistent environment backends are disabled. Those checks establish available manual controls and scoped driver exclusions.

The binary still links `i2c mw` and `i2c write` help strings and enables `CMD_I2C`, `I2C_EEPROM` and `NVMEM`. Generic I²C writes can target nonvolatile devices on a reachable bus. Both I²C controllers are disabled in the paired control FDT, so reachability in the proposed execution context is unproven. `CMD_EXT4_WRITE` and `FAT_WRITE` also compile `ext4write` and `fatwrite`. They require a writable block device, and the checked config does not prove a reachable nonvolatile block device. `CMD_FRU` and `CMD_ZYNQ` remain enabled for review. Their presence alone does not establish additional write operations. The rebuilt artifact is therefore review-only, with interactive write capabilities recorded for the next no-media decision.

## Remaining pairing and placement gate

The exact replacement zImage is already bound to `88616c07df080da9d1e742945b6c1142302480687a98b9e3b9142207880363e8` in the previous worksheet. That worksheet's older FIT kernel is different. This U-Boot archive supplies no selected replacement FIT, script/environment, selected initrd, or effective Linux FDT. Its appended FDT configures U-Boot and does not fill the Linux FDT slot.

For the next authorized slice, either remove the flagged write commands in a deliberately reviewed rebuild or establish which commands and buses are reachable for the exact proposed configuration and control FDT. Bind the approved U-Boot binary, boot script and environment, replacement FIT and selected kernel/initrd/DT bytes before deriving physical intervals. Resolve staging and entry, relocation plus all runtime reservations, wrapper scratch and kernel output, and final initrd/FDT copies. The 12 prospective intervals in the previous worksheet remain unset. No image was assembled or booted, and no pool was selected.

## Reproduce

```powershell
python -B scripts/verification/verify_uboot_review_archive.py ../target-linux-evidence/uboot-offline-review-02/evidence.tar.gz
python -B tests/dma/board/test_verify_uboot_review_archive.py -v
python -B tests/dma/board/test_w0_uboot_config.py -v
```

The separate Luna High implementation and verification roles ran locally. Four archive cases and six config cases passed. The archive fixtures reject member corruption, a mismatched flat append and a changed file-backed ELF load byte. The real config fixture uses the verified extraction in ignored `build/host/w0-uboot-review-02`. [Exact test output](host-uboot.log)
