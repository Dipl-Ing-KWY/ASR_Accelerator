# V06-08 non-admitting RAM Linux review

This slice begins at `b912b32` and uses the separately retained run-26 routed bitstream and run-27 disabled review FDT. It covers an offline, private functional-baseline kernel build and an inspection-only FIT. The distinct FSBL-only hardware witness belongs to Komma. No board, serial or JTAG operation is in this slice. [Run-27 preflight and rollback](../20261204-v06-08-ram-board-preflight/summary.md)

**PASS actual pinned ARM built-in compile, kernel link, zImage and independent FIT extraction. NOT READY FOR VOLATILE LOADING.** The terminal attempt is `build/ffn3-builtin-ram-linux-02`. `build.log` records both W0 owner object compiles, `LD vmlinux`, `NM System.map` and `OBJCOPY arch/arm/boot/zImage`. `fit-verified.txt` records byte equality of the FIT and all three extracted payloads against the host outputs. Both VM sessions ended with `poweroff`.

| Artifact under the terminal attempt | SHA-256 |
|---|---|
| `evidence.tar.gz` | `c4b433e0c3e98c6b4bd2b4109699368bf9959034ec7815fd9fb9b3b4eb6e5a37` |
| `evidence/config.resolved`, equal to `embedded.config` | `a2cdfe0daec6e61832838f328c70ea1e4ece276c0bf61347b98e50b98f804bd8` |
| `evidence/vmlinux` | `cb728f7ed5889b3abdd99822c5085e7562219f556d0b195f9fe4529885f02779` |
| `evidence/System.map` | `b63d1f2b1a32216d9c330d4ccef60c6cccc6ca5a8b89ca8750bf9d9ce9f0d68b` |
| `evidence/zImage-wrapper.elf` | `5222d7bec9bfa4b102cbe220db12a32ec6633bf25ff522f2ff14a8e9790f3776` |
| `evidence/zImage` | `8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59` |
| `fit-review/review.itb` | `83563087d0467f4a964b6752cc8ded3f34ed32973eae6526242552d75ca05fad` |

The host ARM `objcopy` rebuilt both raw images byte-for-byte from their paired ELFs, and host `nm` matched all eight owner symbol lines in `System.map`. The archive verifier inflated the wrapper payload to exactly the exported 12,803,424-byte `Image`. The wrapper’s map export is its exact `nm` symbol table. The separate `dumpimage` process listed the final review configuration and extracted the same 5,070,032-byte zImage, 568-byte ramdisk and 14,485-byte input DTB into independent files. The host compared all three SHA-256 hashes and the hash of the received FIT. [Linked layout](kernel-layout.json) · [Retained artifact hashes](artifacts.sha256)

The ten RAM DT/PID1 tests and six U-Boot archive tests passed, and the FIT verifier rejected a different kernel of the same size. The configured GPT-6 Luna High implementation role prepared the kernel runner and the separate verification role independently reviewed the placement. The verifier’s native fixture execution was blocked by its command-provisioning error. The supervisor ran the independent installed GNU cpio and U-Boot `dumpimage` checks locally in the active build VM. The first provenance-only fixture used an older kernel and is separate from the final FIT.

## Private configuration and payload policy

The runner uses pinned AMD Linux `31626ef92ff11f9d3dee01926720572666fcc65a`, original board config SHA-256 `486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486` and the existing ARM GCC 13.4.0 environment. Only the private input seed changes `CONFIG_OF_OVERLAY`. Attempt 01 stopped before the build at the strict semantic comparison. `olddefconfig` adds `# CONFIG_OF_OVERLAY is not set` and removes the old `CONFIG_OF_OVERLAY=y` plus `CONFIG_OF_CONFIGFS=y`, `CONFIG_OF_DYNAMIC=y`, `CONFIG_OF_RESOLVE=y`, and `CONFIG_SPI_DYNAMIC=y`. Attempt 02 accepts exactly this set. The pinned Kconfig makes OF configfs depend on overlays, overlays select OF dynamic and OF resolve, and SPI dynamic derives from ACPI, OF dynamic or SPI slave support. The production config and registered VM baseline remain intact.

`ASR_W0_LINUX=1` links the built-in owner for inspection with an empty `ASR_W0_ATTEST_DIR`. The zero board seed prevents admission and `/dev/asr-w0-ffn3` registration. The reviewed input FDT SHA-256 `cf909cc3e8f153fd7750df76b3f6e9158ae28260d638b6fa28d87a903fa0511a` disables W0, MMC, PL330, networking and other nonessential peripheral nodes. It carries no pool or stale initrd reservation. There is no positive attestation, IRQ mapping or selected DDR allocation.

The exact standalone PID 1 uses ARM EABI5, a single executable LOAD segment, a non-executable stack and no dynamic interpreter. It obtains fd 1 flags and applies `O_NONBLOCK`, makes at most one console write, then pauses. The gzipped `newc` initramfs contains only `dev`, `dev/console` (character 5,1) and `init`. GNU cpio independently listed that inventory and reproduced PID 1 SHA-256 `200f1c1412bd4508bfc9ec858b25c5bd841e73045895d15635d9ef9302716b46`. The initramfs SHA-256 is `ab42831ba0f4c736b220cb507e00dcd1471deb6402be1eb67293e5bd9d2e6f7f`. The resolved kernel enables external initrd, gzip and ELF, with an empty builtin initramfs source and empty builtin command line. Inert PID 1 does not control pre-PID1 driver or architecture actions.

## Volatile loading remains blocked

The selected **review pair** is check-03 flat U-Boot SHA-256 `3e8f72478bf7c82d993b59759e9997295d06001d833074051215038b049405b4` and its matching ELF/map and appended control FDT SHA-256 `be6f90025ee0de5a50e5753ad45c640feecb0827cf468c2d17b2a195688f9537`. Check-03 is archived at `6a68f0aec11cf425c567f121c12814d6a2058fd2dfaae40c1e68b04197971a67`. The flat/ELF/map and appended FDT were reconstructed and checked again. The successfully witnessed old flat U-Boot was a different binary and its manual addresses are historical. The review FIT omits `load` and `entry` for all three inline members. No volatile loading or execution command is selected. [Check-03 export audit](../20261203-v06-08-ffn3-uboot-check03/summary.md)

| Phase | Bound fact and remaining proof |
|---|---|
| FSBL and external staging before LMB | Run-27 bound the exact FSBL and current route/bitstream and found matching generated PS initialization bytes. A separate latch-zero FSBL witness can qualify nominal clock for its scope. The proposed U-Boot load/entry and FIT staging ranges remain unset. Validate the complete write set and disjointness while the old boot mode and SD are physically excluded. |
| U-Boot entry and control FDT | ELF `_start`/entry is `0x04000000`. If staged at that VMA, flat bytes occupy `[0x04000000,0x040527b8)`, with the appended control FDT starting `0x0404f088`, inside the linked BSS envelope `[0x040475f8,0x04053e68)`. Linked `_main` loads the initial SP `0xffff1f30` and subtracts `0x8d0` for early reservation, ending at `0xffff1660` before further stack calls. This uses high OCM previously included in the FSBL zero-fill extent. `_main` calls `board_init_f` before `relocate_code` and zeros BSS afterward. The linked `reloc_fdt` has a separate conditional copy. Prove the FSBL relinquishment, complete stack bounds, actual relocation target, control-FDT survival and disjointness. |
| Manual command path and media | Audited no-media U-Boot compiles `bootdelay=-1` and no default `bootcmd`/`preboot`. Targeted persistent writers are absent, while mutable env/FDT, `sysboot`, memory and arbitrary execution remain. Any eventual commands must be explicit, bounded and conditioned on separately confirmed SD absent and JTAG latch zero. No autoboot, disk scan, media command or fallback is approved. |
| FIT kernel copy and entry | Linked `bootm_run_states` calls `image_decomp` at `0x04002338`, initrd placement at `0x040023a8`, and the payload FDT reservation import and relocation at `0x040024dc` and `0x040024e8`. Therefore review `LOADOS` writes before depending on payload FDT protection. Specify the exact FIT location, kernel load and entry, copy bounds and ordered bootm path. |
| zImage wrapper | The new wrapper is linked at zero, with gzip `[0x66d6,0x4d5c9c)`, file-backed extent `[0,0x4d5cd0)`, BSS `[0x4d5cd0,0x4d5ce8)` and linked stack slot `[0x4d5ce8,0x4d6ce8)`. Kernel entry is linked at `0xc0008000`, and BSS ends at `0xc0c64710`. Physical `D` follows the actual PC and FDT through `AUTO_ZRELADDR`. Bound wrapper self-copy/restart, descending stack, decompressor workspace, final Image/BSS and possible pre-output page tables with those exact physical inputs. The offsets alone cannot establish disjointness. [Prior wrapper method](../20261203-v06-08-ffn3-kernel-layout/summary.md) |
| Initrd and Linux FDT | Bound initrd and DT component staging and all U-Boot relocations/padding/fixups separately from the control FDT. The input FDT intentionally lacks the historical initrd properties and header reservation. Prove the final FDT’s `linux,initrd-start/end`, bootargs and active peripherals, final U-Boot LMB and Linux early reservations agree with the live bytes. Input DT SHA-256 is not the final effective Linux FDT hash. |
| Early Linux and failure paths | Stock architecture keeps normal PS init, including DDRC/PM and Zynq cpuidle paths which can bypass device-status gating. The inert initrd does not establish a safe inherited watchdog state. Require the exact early boot assumptions and effective FDT, no persistent media even on init failure and no unreviewed traffic. This requires review of the inherited watchdog, IRQ and clock state. [Pre-PID1 audit](../20261203-v06-08-pre-pid1/summary.md) |

Keep the run-27 rollback unchanged. Power off before restoring the recorded SD switch setting and original intact card, then compare the cold stock kernel, latch, FDT and SD state against Komma’s baseline. No physical RAM Linux boot is authorized by this report or implied by the FIT inspection.

## Reproduce the private build

```powershell
$base = 'build/w0-ram-linux-candidate'
New-Item -ItemType Directory -Force $base | Out-Null
$arm = 'D:/vivado/2025.2/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-'
& "${arm}gcc.exe" -nostdlib -static -no-pie '-Wl,--build-id=none,-e,_start,-z,noexecstack' `
  -o "$base/init.arm" tests/dma/board/w0_ram_maintenance/init.S
if ($LASTEXITCODE) { throw 'PID 1 build failed' }
pwsh -NoProfile -File scripts/build/run_w0_ffn3_builtin_vm.ps1 -RunId ram-linux-repeat -RamReview
if ($LASTEXITCODE) { throw 'Private build or FIT verification failed' }
$run = 'build/ffn3-builtin-ram-linux-repeat'
$archiveHash = (Get-Content "$run/evidence-archive.sha256").Trim().ToLowerInvariant()
python -B scripts/verification/review_w0_ram_kernel_archive.py "$run/evidence.tar.gz" $archiveHash
```

The wrapper starts the existing local VM headless only if it was powered off and no Vivado process is active. It uses the existing pinned loopback SSH identity, builds at two jobs in a private guest directory, exports the evidence and independently checks the FIT with the installed U-Boot tools before requesting graceful poweroff.
