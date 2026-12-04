# RAM-only W0 board preflight

## Decision

The local artifacts support a separately authorized **non-DMA, non-admitting RAM boot** after an exact replacement payload set is assembled and checked. They do not support enabling the W0 owner or running FFN3 yet. The manifest produced by the existing RAM-input workflow still has `status=BLOCKED`, `boot_qualified=false`, and null final image, FDT, initrd, boot command and address selections. Current W0 kernel code uses a zero compile-time board configuration without a generated `asr_w0_boot_attestation.h`. It therefore does not register `/dev/asr-w0-ffn3`. Keep that property for the first candidate boot.

## Reusable, hash-bound historical inputs

| Artifact | SHA-256 | Scope |
|---|---|---|
| Preserved FSBL ELF `asr-w0-clock-p0/fsbl/executable.elf` | `a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f` | ELF and load-extent facts. Historical 100 MHz JTAG run reached handoff at PC `0xe3c8`. |
| Routed XSA `asr-w0-clock-p0/navigator-w0-100mhz.xsa` | `dffd3a9d382a19a38050f6553e7fb47186f64d4fde031571d8d53556d15504a1` | HWH says PS DDR `[0x00100000,0x40000000)`, `PCW_USE_HIGH_OCM=0`, and W0 MM2S/S2MM decode HP0 at offset zero across the 1 GiB aperture. This does not prove a runtime DDR mapping or free range. |
| Embedded XSA `ps7_init.c` | `de789ae3b9cdbb49b4f01c5ae413517699a8925f4a757837a6e6d8919d414c48` | Matches the source preserved with the FSBL. Exact linker map and source-to-ELF proof remain absent. |
| Historical routed-clock BOOT.BIN `asr-w0-clock-p0/BOOT-W0-100MHZ-AUDIT.BIN` | `ab78849597abb01938b8bddb86942952fc3b02cbe70a89b92560313e014a56cf` | Bootgen inspection identifies FSBL, U-Boot ELF and `system.dtb` partitions. It is not a new routed FPGA bitstream. |
| Historical `system.dtb` | `a8bd2ea0d8544926b361704385583845ec97adb1243b934918005d3cb1fe6c40` | Bootgen source DT only. It is not the final Linux FDT after bootloader fixups. |
| Separate historical U-Boot ELF | `9c71e5fd1a76cd7955932090a3b349007991f01edf47f6cc0aad6e7701a2e279` | A preserved ELF, without a paired map and without proof it is byte-matched to the successfully witnessed flat U-Boot. |
| Separate historical `W0-MAINTENANCE-AUDIT.ub` | `2efb49322c7708dde912eed8370f5caa6c909a9455db50670e63e02b8e4b9b85` | Historical bundle only. Do not select as the current owner candidate. |
| Successful historical no-media FIT `asr-w0-clock100-ram-final/W0-CLOCK100-NO-MEDIA-AUDIT.ub` | `0840239c81aa13f5cf8a86e43fccd54a498347127a6d51f62b143144c5a56808` | Old configuration. It contains a 5,345,008-byte historical kernel, historical Linux FDT and a non-inert 15,545,620-byte initrd. |
| Flat U-Boot in the successful historical RAM run | `41151571b127ba3e559d709cc520e104a31a9fe5662834646a2c12ac0fc5186` | Historically witnessed at `0x04000000`. Its appended control FDT is not paired with the newer U-Boot ELF above. |
| Historical FIT Linux DTB | `95509c013d5af06c7eb60ebec5a783a7eb55aea05c08127da1ac4acf3139dbf1` | W0 is disabled, MMC0 is available, and PL330 is available. It carries old bootargs and an initrd reservation. It is not effective post-fixup FDT evidence. |

The successful historical flow used `asr-clock100-jtag-ram.tcl` followed by `resume-verified-ram.tcl`. It checked BOOT_MODE 0, FSBL handoff PC `0xe3c8`, nominal 100 MHz FCLK0 control, and FDT headers at the historical addresses, then entered the old U-Boot at `0x04000000` with its FIT at `0x08000000`. This proves only that particular old pair. It does not qualify the current routed source or current kernel. The independent historical `jtag-fsbl-clock-only.tcl` run in `asr-w0-clock-p0` printed `configured 100 MHz condition failed`, so use the successful final log for its historical clock conclusion and leave the failed attempt visible.

The reset-stage `W0_ROUTE_ONLY` run produced `build/w0-playback-reset-pipe/route/w0_routed.dcp`, SHA-256 `5929382086df8322d6c5294fb9b16421b330da0022f2945b5fd512b4933f56e6`. The separate offline export from that checkpoint is recorded in the [preflight result](summary.md). Neither artifact has a board witness.

## Linux and DMA admission state

- The pinned replacement Linux source is `31626ef92ff11f9d3dee01926720572666fcc65a`. Its previously built standalone zImage is a review input, SHA-256 `88616c07df080da9d1e742945b6c1142302480687a98b9e3b9142207880363e8`. Bind the exact kernel and current board config again in the selected candidate manifest.
- Stock board config has `CONFIG_OF_OVERLAY=y`. The owner explicitly returns `-EOPNOTSUPP` while overlays are enabled because its boot-attested tree must be immutable. The already reviewed owner links with an all-zero seed and blank attestation include. For a first boot keep the attestation absent and do not enable owner admission. If later enabling it, use a private validation config with only the required reviewed delta and record the resolved output. Never replace the production config.
- The existing historical effective-maintenance DT has no reserved HP0 pool and is not the replacement effective DT. Its historical FIT initrd executes the ordinary SysV startup path. It is not a safe inert maintenance initrd. PID 1, exact bootargs and effective FDT must be selected and hashed together before boot packaging.
- The W0 driver validates the DT SPI specifier `<0 31 IRQ_TYPE_LEVEL_HIGH>`, resolves the runtime Linux IRQ using `irq_of_parse_and_map()`, checks the resolved trigger and compares it with the attested expected IRQ before exclusive registration. Do not hard-code Linux virtual IRQ 42, or assume the virtual IRQ equals the DT SPI number. The current live SD FDT has no W0 resources and does not provide this candidate IRQ mapping.
- The routed DCP proves the W0 register flop reaches PS `IRQF2P[2]` through concat `In2`, clocked from 10 ns FCLK0. XSim already exercises the PL source witness at W0 offset `0x60`. Neither result proves candidate FPGA wiring on the board or Linux IRQ delivery. A later owner candidate needs the hash-matched bitstream, exact effective DT, a source high/low witness across ACK and `synchronize_irq()`, exclusive request success and a single observed handler completion.
- No HP0 arena address is selected. Architectural DDR `[0x00100000,0x40000000)` intersected with the XSA decode is an allowed address class only. It says nothing about free memory. Select a pool only after a prospective RAM boot records effective Linux FDT bytes, complete U-Boot LMB occupancy, bootargs and kernel early reservations, and confirms the translated full rounded spans stay within HP0-backed DDR without intersecting firmware, kernel, initrd, FDT, scratch or other owners.

## Smallest review gates

1. Prepare an immutable candidate manifest binding a new routed bitstream, the chosen FSBL and PS init, a U-Boot ELF/map/flat image/control FDT pair, exact pinned kernel and private resolved config, inert initrd/PID1, Linux input DT and volatile manual command sequence. Preserve the current production SD artifacts untouched.
2. Before any board mode change, validate that manifest offline. Include exact pre-LMB write ranges, `bootm` load/copy behavior before Linux reservation import, U-Boot relocation/stack/heap/FDT, decompression/self-relocation scratch, initrd/FDT staging and final effective Linux memory reservations. Exclude all persistent-media commands and demonstrate the manual command path cannot fall through to SD.
3. After the separate FSBL-only witness described in the [preflight result](summary.md), a separately authorized JTAG/RAM Linux boot can collect console identity and hashes, `/sys/firmware/fdt` bytes, bootargs, `/proc/iomem`, reserved-memory and CMA state, actual clock witness, and owner absence. Keep the W0 DT node disabled, omit owner attestation and leave the pool unset. A disabled descriptor does not establish a Linux IRQ mapping. Stop on any unexpected media mount, W0 admission or address collision. Return through the documented stock SD path.
4. Only after independently reviewing that first capture, derive a private pool/config/attestation from measured exact artifacts and record the dynamic IRQ. The later one-job acceptance is the captured A/B input with exactly 6,144 INT32 Golden outputs and a real exclusive Linux IRQ, matching terminal generation, DMA drain, ordered ACK/source deassertion plus handler quiescence, cache visibility and no retry on error.

## Reproduce the file-only input review

```powershell
$ramHistoryRoot = 'C:/Users/weiyi/AppData/Local/Temp'
$evidence = '../target-linux-evidence'
python -B scripts/verification/w0_maintenance_inputs.py `
  "$ramHistoryRoot/asr-w0-clock100-ram-final" `
  "$ramHistoryRoot/asr-w0-clock-p0" `
  "$evidence/kernel-080da30-attempt1/evidence.tar.gz" `
  "$evidence/effective-maintenance.dtb"
```

The full RAM Linux candidate is still blocked. No FIT, boot image or address was selected here. The attached live SD observation was read-only and applies to stock Linux. Its FDT digest is `d57a6e4324b7855b431cfc431ff3dd4c15be83819893bcd167eda7145c6b7c8e`, FCLK0 is the old 50 MHz setting and gated, and no W0 device is described.
