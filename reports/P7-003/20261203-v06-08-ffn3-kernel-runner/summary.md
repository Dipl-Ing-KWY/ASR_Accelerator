# V06-08 offline private ARM kernel build

The W0 architectural DDR candidate is `[0x00100000,0x40000000)`. AMD UG585 v1.15 Table 1 specifies DDR for AXI_HP and CPUs/ACP throughout that interval, regardless of low remap. Exclude all low aliases below 1 MiB and high OCM `[0xfffc0000,0x100000000)`. Intersecting that architectural map with the verified PS DDR settings, both routed zero-offset HP0 mover ranges and the maintenance DT RAM extent preserves the candidate interval. The corresponding historical artifact hashes are in the [placement report](../20261203-v06-08-ffn3-placement-provenance/summary.md). This establishes address type and aperture at design scope. Pool ownership and occupied replacement-boot ranges still need their own evidence. [AMD UG585 Address Map](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Address-Map?contentId=YyWiRDziY_R5p9ZPDZc1cg) · [AMD UG585 Mapping Summary](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Mapping-Summary?contentId=swUcNr1wVuox6bz0pJl5HA)

## Run in the offline build VM

Use the reviewed ASR checkout or a copy containing the runner and its tracked input files. Source the original PetaLinux ARM SDK environment before running the following Bash commands. The source path below is the one recorded by the prior exact-target build. The output parent must be an existing persistent directory with sufficient room for a private source copy, build objects and evidence. Default parallelism is four.

```bash
set -euo pipefail
linux_src=/home/ubuntu/navigator-sd-firstboot-r2/navigator-linux/build/tmp/work-shared/zynq-generic-7z020/kernel-source
review_out="$HOME/asr-w0-reviews/ffn3-private-kernel-01"
mkdir -p -- "$(dirname "$review_out")"
export CROSS_COMPILE=arm-amd-linux-gnueabi-
bash scripts/build/build_w0_pool_kernel_review.sh --preflight "$linux_src" "$review_out"
bash scripts/build/build_w0_pool_kernel_review.sh "$linux_src" "$review_out"
test -f "$review_out/COMPLETE"
(cd "$review_out/evidence" && sha256sum -c SHA256SUMS)
```

The [runner](../../../scripts/build/build_w0_pool_kernel_review.sh) archives Linux commit `31626ef92ff11f9d3dee01926720572666fcc65a` into the output tree and requires ARM GCC 13.4.0 with target `arm-amd-linux-gnueabi`. If the SDK does not put those tools on PATH, set `CROSS_COMPILE` to the SDK's absolute tool prefix. Preflight checks inputs and destination without building or creating files. Use a fresh output directory for each attempt.

The runner preserves the exact generated seed, saves a separate input with MMC and MTD disabled, runs `olddefconfig`, and checks the actual resolved config. It requires external initrd support and empty embedded initramfs and firmware lists. A failed config check stops before the build. The only build target is `zImage` and its dependencies. The existing static audit code reserves an initially disabled IRQ and observes PS clock state only if booted later. This runner packages no FIT and provides no pool binding. It compares the final config to the validated copy.

The evidence directory contains the resolved config, compiler and source identities, build logs, `vmlinux`, `System.map`, `Image`, `zImage`, kernel and wrapper linker scripts, the compressed wrapper ELF, both ELF headers/sections/segments/symbols/relocations, sorted symbol listings and wrapper disassembly. Build metadata uses the pinned commit timestamp. The kernel tree and object tree remain available for follow-up. Treat a directory without `COMPLETE` as a failed or incomplete attempt. Export the entire `evidence` directory and the completion marker as one evidence bundle. Shut down the build VM after the offline output is exported.

## Collect prospective layout inputs

These are additional file-only collection commands for the exact proposed boot inputs when available. They do not assemble or boot a FIT. Save their output separately to preserve the runner's evidence manifest. Set each variable to the artifact actually proposed for the replacement boot, including the exact command or environment script that sets load addresses and boot limits.

```bash
mkdir -- "$review_out/placement-inputs"
place="$review_out/placement-inputs"
sha256sum -- "$uboot_elf" "$uboot_bin" "$uboot_map" "$boot_script" \
  "$fit_image" "$effective_input_dtb" "$initrd" "$xsa" "$hwh" "$routed_bd" "$routed_dcp" \
  > "$place/inputs.sha256"
"${CROSS_COMPILE}readelf" -W -h -l -S -s -r "$uboot_elf" > "$place/u-boot.readelf.txt"
dumpimage -l "$fit_image" > "$place/fit-layout.txt"
unzip -Z1 "$xsa" > "$place/xsa-members.txt"
unzip -p "$xsa" navigator_ps.hwh | cmp - "$hwh"
grep -Ei '(^|[[:space:]])(restart|wont_overwrite|input_data|input_data_end|_edata|_end|__bss_start|__bss_stop|__image_size|_start|decompress_kernel)$' \
  "$review_out/evidence/zImage-wrapper.elf.nm.txt" > "$place/wrapper-symbols.txt"
```

If a map or paired input is unavailable, record that gap before any placement review. Check that the selected FIT actually references the exported kernel, DT and initrd by extracting the selected subimages and comparing their hashes. Retain U-Boot relocation/stack/LMB evidence for the matching build and boot script. The previous JTAG addresses remain historical. The wrapper's ELF addresses describe its linked layout. Physical write bounds require the proposed zImage load/entry and execution mode, the linked kernel footprint including BSS, and an audit of the pinned wrapper's relocation, decompression target, scratch, stack and FDT handling. `CONFIG_AUTO_ZRELADDR` makes the runtime entry context relevant. Unresolved intervals stay excluded from pool selection until a separately authorized replacement boot can verify layout and allocator exclusivity.

The host fixture passed Bash syntax, ten preflight cases and the guard that traps any unexpected `make` call. The fixture used fake Git and compiler queries. Actual Kconfig resolution, ARM compilation and evidence export remain for the offline VM run. The supplied AMD references were cited from the handoff without external retrieval. [Host preflight log](host-preflight.log)
