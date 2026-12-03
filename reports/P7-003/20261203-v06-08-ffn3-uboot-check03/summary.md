# V06-08 check-03 U-Boot export

The targeted no-media build checks pass for the exact exported candidate. Boot qualification and DDR placement remain blocked. The archive verifies against SHA-256 `6a68f0aec11cf425c567f121c12814d6a2058fd2dfaae40c1e68b04197971a67` and all 22 manifest members. The archive records `REVIEW_ONLY`, `BUILD_AND_LINKED_CHECKS_PASS` and zero build and wrapper exit codes. The export's VM state record says `poweroff`.

The 337,848-byte flat image has SHA-256 `3e8f72478bf7c82d993b59759e9997295d06001d833074051215038b049405b4`. Its bytes match the paired ELF's file-backed sections with objcopy padding, followed by the exact control FDT. It differs from both earlier flat binaries. Prior hardware observations bind only to their historical inputs.

## Resolved Kconfig and linked exclusions

The sibling rebuild recipe hashes to `80172ad28654ff4819588dd08e1097a370ec30d1de385448cd51a42d52ec5577`. It copies the pinned seed `76c2009e509fffbfb9e9f4715ac32fa809e31dfcf78d79887f1edc9f2b2d4955` before `olddefconfig` on U-Boot `a09d2660433d3d1ade6a14a82b21a13c2bbb3821` with ARM GCC 13.4.0. The host re-creates the seed byte-for-byte, applies the archived baseline-to-resolved diff and compares the result to the archived config `ebd01a4bb62ea8daf183d849fcbf33322e42f43b9fe5718488bfd25118c6d14d`. All 19 targeted selectors are off or absent. No new symbol is enabled. Resolution pruned I²C-dependent settings and also removed `CMD_RANDOM` and `LIB_RAND`. The manual controls and inherited storage exclusions pass. The selector export records reverse-selection sites, including `boot/Kconfig` selecting generic filesystem commands and `cmd/Kconfig` selecting the ext4 backend. The resolved and linked outputs establish the outcome for this build.

| Surface | Linked and config evidence |
| --- | --- |
| I²C, EEPROM, NVMEM | The I²C command, EEPROM entry points, FRU and Zynq commands are absent in the reviewed command table. I²C core/DM, Cadence, mux, EEPROM and NVMEM are off. Both I²C controller nodes in the exact control FDT are disabled. |
| FAT, ext4 and generic filesystem writes | `fatwrite`, `ext4write` and generic `save` are absent. The backend write selectors are off, and the reviewed linked writer symbols are absent. The linked `fs_write_unsupported` stub and filesystem read/list commands remain. The archived generic FS command source defines `save` through the wrapper that is absent from the linked image. |
| Environment and fuse | The compiled environment uses NOWHERE. The ELF's `env` subcommand table contains `default delete edit export grep import print run set exists`. It contains no save or erase entry. The standalone `saveenv`, `eraseenv` and `fuse` registrations are absent. |

## Static route to the manual prompt

The control DT has SHA-256 `be6f90025ee0de5a50e5753ad45c640feecb0827cf468c2d17b2a195688f9537`. It begins at flat offset `0x4f088`, the linked `_end` at `0x0404f088`. The linked `fdtdec_setup` starts with that address, checks the `fdtcontroladdr` environment override and prepares the tree. The compiled default environment has no such override, sets `bootdelay=-1`, and has neither `bootcmd` nor `preboot`. It retains entries such as `bootcmd_jtag`, `boot_extlinux` and `distro_bootcmd`, which matter if called manually. The control DT has no `/config` node to provide `bootdelay`, `bootcmd` or `bootsecure` overrides. Its `/chosen/stdout-path` selects `serial0:115200n8`.

The linked `run_main_loop` calls `main_loop`. The latter initializes the CLI, processes the delay and FDT options, then calls `autoboot_command` and `cli_loop`. The archived autoboot source suppresses command execution at delay `-1`. Its manual-prompt path assumes the reviewed bytes and default early state survive staging and relocation and that initialization succeeds. No prompt or successful boot was witnessed for this candidate.

The console retains GPIO and its Zynq driver, `bind`/`unbind`, `sysboot`, read/list filesystem commands, mutable FDT and environment commands, clock controls including `clk setfreq`, arbitrary memory controls (`md`, `mm`, `mw`, `nm`, `cp`, `mtest`), and execution paths such as `go`, `bootelf`, `bootz`, `run` and `source`. `env import` and `env export` interact with RAM, `env run` executes environment commands, and `setenv` and `editenv` change the active environment. The linked `bootm` table registers `start loados ramdisk fdt cmdline bdt prep fake go`. This review covers the selected RAM-only command flow and targeted persistent-media removals. Arbitrary console access can change hardware state or execute other code.

## Boot input and placement blocker

The [worksheet](worksheet.json) binds the check-03 U-Boot export and the verified replacement Linux archive and zImage. Prospective FSBL/handoff and HP0 design selection, staging and entry script, manual prompt command sequence and volatile environment, replacement FIT and selected configuration, initrd, input Linux DTB and effective Linux FDT remain unset. The U-Boot control FDT and its own reservation entry describe the bootloader input and supply no final Linux reservation witness.

The ELF entry, load origin and linked `_start` are `0x04000000`. Its file-backed load ends at `0x0404f088`. The linked copy boundary and BSS start are `0x040475f8`; BSS ends at `0x04053e68`. The flat extends to linked-origin-plus-size `0x040527b8`, so a staging decision at that origin would require proving the control FDT survives the BSS overlay, including relocation and padding. All physical intervals remain unset.

The next gate is to bind a proposed RAM-only staging and execution manifest to exact FSBL/handoff, routed HP0 mapping, FIT configuration and payload bytes, and volatile command environment. Then audit pre-LMB external staging writes, early stack/heap/tables and control FDT copies, and `bootm LOADOS` writes before the Linux payload FDT reservation import. Reconcile the wrapper and kernel writes with final U-Boot LMB and early Linux reservations from the effective Linux FDT. DDR pool selection depends on that overlap and exclusivity evidence.

## Reproduce

```powershell
$e = '../target-linux-evidence/uboot-nomedia-check-03'
python -B scripts/verification/verify_uboot_nomedia_check.py "$e/evidence.tar.gz" --baseline "$e/inputs/baseline.config" --seed "$e/inputs/seed.config"
python -B scripts/verification/w0_uboot_nomedia_worksheet.py "$e/evidence.tar.gz" "$e/inputs" ../target-linux-evidence/kernel-080da30-attempt1/evidence.tar.gz
python -B tests/dma/board/test_verify_uboot_nomedia_check.py -v
```

[Host results](host.log). This turn used the two named GPT-6 Luna High roles, `asr_implement` and `asr_verify`, with local GPT-6.2 Sol Medium supervision.
