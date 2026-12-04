# Navigator SD boot review and rollback

**An offline 100 MHz SD review package is staged. It is not install-ready.** No card, board, debugger or VM was accessed. The package preserves the working stock Linux kernel, autologin RAM rootfs, boot script and U-Boot partition. It changes the FSBL to the audited 100 MHz build, adds the routed W0 PL partition, and changes exactly one FIT DT property for Linux to adopt the inherited FCLK0. FFN3 remains disabled. Cold SD behavior and legacy operation with the changed PL/clock remain unverified.

## The stock rollback set

`build/w0-sd-review-r46/rollback-stock` contains byte-exact copies of all three files. The restored-SD UART capture at `C:/Users/weiyi/AppData/Local/Temp/asr-w0-clock-p0/sd-post-jtag-20261203T144227258Z-uart.log` recorded these same hashes on the running card, stock `6.12.40-xilinx-g31626ef92ff1`, and the FAT partition mounted as `/dev/mmcblk0p1`. The in-boot FDT hash was `d57a6e4324b7855b431cfc431ff3dd4c15be83819893bcd167eda7145c6b7c8e` after U-Boot fixups. These are historical observations. The sole SD was not checked in this turn.

| File | Local source under `D:/Github_Project/ASR_Accelerator/artifacts/board` | SHA-256 |
| --- | --- | --- |
| `BOOT.BIN` | `navigator_petalinux_20261122` | `66a5b1a993a6c138682ce93e871423aa726a7fe3056d63f5ac31681896d02671` |
| `boot.scr` | `navigator_petalinux_20261122` | `4c7ed60cad10872084bf727b2c9ab0eca9eab992635cf3abf67dfe7ed9cc7807` |
| `image.ub` | `20261124-navigator-serial-autologin` | `caa9ec2d14f9372b3d67331c0115d7c031a51faacb3c74016f44610c729d09d9` |

The earlier `navigator_petalinux_20261122/image.ub` is also present and hash-verified as `7f3e5bc08706125bc3b694c82cc8305954d410ca24df62888e2b619e4521a13c`. It is the pre-autologin fallback, not the current stock rollback. `build/board/sd_e_backup_20261121_214055` in the historical checkout is a pre-first-boot file-directory backup, distinct from the installed boot files. There is no verified current full-card sector image in the reviewed inputs. The original boot file set totals 21,820,494 bytes.

## Review package

| File under `build/w0-sd-review-r46` | Bytes | SHA-256 |
| --- | ---: | --- |
| `BOOT.review.bin` | 5225968 | `1beae7b268576ee24434268373b1e39ef31e087da19d367bb7137f85dfbf3c74` |
| `image.review.ub` | 20636264 | `cc6e1a50dd56c41d003c93d6a0320953b8528d7c20f24d48ab49ea75d1190f7d` |
| `rollback-stock/boot.scr` | 3830 | `4c7ed60cad10872084bf727b2c9ab0eca9eab992635cf3abf67dfe7ed9cc7807` |

The wrapper produced these bytes with installed Vivado Bootgen 2025.2. `bootgen.stock.log`, `bootgen.review.log`, the BIF and the independent binary audit establish four ordered partitions. The stock FSBL contains three `0x00600600` entries. The exact candidate FSBL ELF used in the prior JTAG witness, archived 100 MHz XSA and packed candidate FSBL all passed the three-entry `0x00300600` audit. The XSA and run-26 HWH agree on SD0 MIO40–45, card detect MIO10, UART0 MIO14/15 and the IO PLL 6×3 clock. The XSA binds PS initialization. The routed DCP and bitstream have their own hashes in the package manifest.

| Candidate partition | Audited result |
| --- | --- |
| FSBL | 98,320 bytes, load/entry zero, byte-identical to the archived 100 MHz audit FSBL partition. |
| PL | 4,045,568 bytes, type `0x20`, exact routed `.bit` payload word-swapped with the observed Bootgen trailer. |
| U-Boot | 1,058,080 bytes, load/entry `0x04000000`, byte-identical to the installed stock partition. |
| Control DT | 18,032 padded bytes, load `0x00100000`, byte-identical to the stock partition. This is separate from the FIT Linux DT. |

The unchanged script CRCs and `mmc0` FIT path passed. It loads `image.ub` at `0x10000000` and boots that FIT. Its existing `uEnv.txt` and other fallback behavior is preserved. The unchanged default FIT configuration loads the ARM kernel at `0x00200000` and keeps the stock autologin RAM disk. The only FIT changes are `fclk-enable` bit 0 and the Linux DT's SHA-256 field. The selected kernel and ramdisk are byte-identical to stock, and the FIT parser rechecked all image hashes. The tree has no W0 owner node. The effective DT after U-Boot fixups still needs cold observation. The [RAM one-job package](../20261204-v06-08-ffn3-board-handoff/one-job.md) has different init and admission requirements and is excluded from this SD package.

## Gate for any later card work

Historical MBR, FAT32 and RAM-root evidence supports **file-only** replacement. No formatting, repartitioning or ext4 rootfs is required. Before a separately approved trial or eventual installation, identify the physical card without relying on a drive letter, check its partitions and free space read-only, save a boot-directory inventory including `uEnv.txt` or other boot overrides, and copy the actual current `BOOT.BIN`, `boot.scr` and `image.ub` off-card. Compare all three to `ROLLBACK.SHA256SUMS`. If any differs, stop and retain the newly captured files before revisiting the baseline. Do not remove any unrelated card file.

The approved publish operation would stage only the two changed files under unused names on the same FAT volume and read back their exact hashes. Keep the originals in a separately named backup and retain the off-card copy. The staged files and three rollback copies total about 47.7 MB before cluster rounding if both are retained on-card. Leave `boot.scr` in place once its hash matches. With the board powered off, finish both replacements, flush and safely eject, then verify the two final names and the unchanged script before powering on. FAT does not provide an atomic transaction across both files. On any failure, keep power off and restore all three original names from `rollback-stock` or the matching fresh off-card copy. Verify the three hashes, flush and eject before retrying stock SD boot. No card-writing tool is included in this package.

**Remaining qualification:** establish cold SD mode `0x5` and that the BootROM/FSBL reads the package, programs the PL partition and releases reset/shifters. Boot the matching stock userspace, confirm the SD FAT automount and effective FDT, verify nominal FCLK0 and CCF plus read-only W0 identity, and smoke-test the preserved legacy path. The earlier JTAG/RAM observations do not cover SD BootROM, FSBL PCAP from SD or the stock U-Boot fixups. An independently approved qualification medium is preferable. With only this card, root needs a separate reversible qualification trial before this candidate can be called ready. The current request to copy the image once ready leaves that trial pending. A functional FFN3-by-SD image also needs the separate private owner build and physical one-job evidence. No VM build is required to reproduce this review package.

```powershell
D:/Python/python.exe -B scripts/verification/stage_w0_sd_review.py build/w0-sd-review-repeat
D:/Python/python.exe -B tests/dma/board/test_w0_sd_review.py -v
D:/Python/python.exe -B scripts/verification/check_w0_fsbl_clock.py boot build/w0-sd-review-r46/BOOT.review.bin
```

Four HOST tests passed, including a real Bootgen repeat with matching file hashes, corruption of each partition, wrong script CRC, corrupt FIT hash and ambiguous FIT replacement. The existing clock audit passed on the actual XSA, FSBL ELF and new BOOT container. SHA-256 manifests beside the staged files preserve the complete inputs and rollback evidence.
