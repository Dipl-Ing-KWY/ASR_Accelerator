# V06-08 RAM board preflight

**Ready for separately coordinated FSBL-only clock verification. RAM Linux boot and FFN3 admission are blocked.** This job left the live board, mounted SD and stock Linux untouched. Komma’s stock SD witness remains the baseline. Its FDT SHA-256 is `d57a6e4324b7855b431cfc431ff3dd4c15be83819893bcd167eda7145c6b7c8e`, boot-mode latch is `0x5`, and FCLK0 is nominal 50 MHz and gated. It has no W0 resources and uses `CONFIG_OF_OVERLAY=y`.

## Verified offline artifacts

Run-26 ended successfully on `8fe8e52`. The routed checkpoint at `build/w0-playback-reset-pipe/route/w0_routed.dcp` hashes to `5929382086df8322d6c5294fb9b16421b330da0022f2945b5fd512b4933f56e6`. Its 10 ns setup/hold slack is +0.065/+0.062 ns. W0 build `f6060002` retains IRQ through concat `In2` to PS `IRQF2P[2]` (SPI31), with W0 on HP0 and audio on HP1. The route and reports remain at their original paths. [Run-26 evidence](../20261204-v06-08-w0-playback-reset-pipe/summary.md)

All new files below are relative to the ignored `build/w0-ram-board-preflight` directory. [Artifact hashes](artifacts.sha256)

| Artifact | Result |
|---|---|
| `pl/w0-run26-review.bit` | 4,045,699 bytes, SHA-256 `7445626b2862c291bc3069688743cd9f1011f3e0c569e70b2c7aa1f8389b09e4`. Vivado 2025.2 opened the exact DCP, checked XC7Z020 and 10 ns FCLK0, then `write_bitstream` succeeded with zero DRC errors. See `bit-export.log`. This bitstream was never loaded. |
| `identity/run26-navigator_ps.hwh` and `identity/ps7_init.c` | Current run-26 generated files. The HWH declares 100 MHz FCLK0, the W0 CPU aperture at `0x43c40000–0x43c4ffff` and both W0 movers decoding HP0 aperture `0x00000000–0x3fffffff`. The PS source is byte-identical to the source embedded in the preserved XSA at SHA-256 `de789ae3b9cdbb49b4f01c5ae413517699a8925f4a757837a6e6d8919d414c48`. The preserved XSA is historical and was not produced by run-26. |
| `identity/clock-only-fsbl.elf` | 367,248 bytes, SHA-256 `a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f`. ELF and historical XSA each pass the exact three nominal-100 MHz clock table checks. The archived ELF previously reached PC `0xe3c8` in JTAG mode with `ctrl=00300600`, `pll=00036008`, `lock=0000003f`, and `gate=00000000`. Its source-to-ELF linker map remains unavailable. |
| `linux-review/disabled-review.dtb` | 14,485 bytes, SHA-256 `cf909cc3e8f153fd7750df76b3f6e9158ae28260d638b6fa28d87a903fa0511a`. Semantic comparison against the trusted historical input allows only the reviewed device disables and `/chosen` replacement. W0/MMC/PL330/network and other nonessential compatible devices are disabled. UART and essential PS devices stay available. There are no inherited initrd properties, old header reservations, or allocator reservation. `dtc.log` retains numeric clock-phandle warnings from the byte-preserving representation. Policy round-trip passed. These are input DT bytes only. |
| `linux-review/private-overlay-off.config.seed` | SHA-256 `a15fb8cf514dc28258cf47017121768a8fed1b053abaed28f104a230dbdf4386`. It changes only `CONFIG_OF_OVERLAY=y` to `# CONFIG_OF_OVERLAY is not set` in the archived stock config. It still needs pinned `olddefconfig`, semantic diff review and an actual built-in link and zImage from the functional baseline. The original config remains unchanged. |

The host ran four mocked tests of the exact clock-only Tcl entry point, ten existing RAM DT/PID1 policy tests, and nine historical boot-input tests. The clock-only tests cover the full allowed sequence, wrong ELF before connect, SD latch before halt/download, bad PC, 50 MHz, forced/effective bypass, unlock and gate. They did not execute XSDB. Preparation and independent Linux owner review ran separately under the configured GPT-6 Luna High `asr_implement` and `asr_verify` roles. PetaLinux stayed powered off.

## Next physical action for Komma

Coordinate **one volatile FSBL-only witness** with Weiyi. Before using the command, gracefully halt stock Linux, turn board power off, preserve the original SD unmodified and remove it, record the SD switch position, select the board’s known JTAG position, and power on. The guard checks the expected recorded board chain and exact mode latch zero before halting or downloading. It then downloads only the exact ELF, runs to its temporary breakpoint at `0xe3c8`, checks FCLK0/PLL/lock/gate, and leaves the CPU halted. It never writes a FIT/U-Boot payload, configures PL, reads PL registers, enables an IRQ, or runs DMA. It has no Linux CCF witness or clock metrology.

```powershell
# Komma only after separate physical coordination. Do not run on the live SD boot.
& 'D:/vivado/2025.2/Vivado/bin/xsdb.bat' scripts/verification/w0_fsbl_clock_only.tcl `
  build/w0-ram-board-preflight/identity/clock-only-fsbl.elf 2>&1 |
  Tee-Object build/w0-ram-board-preflight/fsbl-clock-only.live.log
if ($LASTEXITCODE) { throw 'Clock-only witness failed' }
```

Require `PASS_FSBL_CLOCK_ONLY pc=0000e3c8 nominal_hz=99999999`. On a mismatch stop the session and collect the log. To return to stock SD, power off, restore the recorded SD switch position, reinstall the original card unchanged, then cold boot and compare the stock kernel, latch, FDT and intact SD to Komma’s baseline. No replacement boot artifact is needed for this rollback.

## Gates before a Linux or DMA candidate

1. Reuse the reviewed no-media U-Boot check-03 pair only after selecting exact flat/ELF/map and appended control FDT hashes, proving control FDT survival, and locking the volatile manual flow. Its targeted FAT/ext4 writes, saved environment and other audited persistent backends are absent, but its console still has raw memory, execution and filesystem read controls. Use the SD-removed physical condition, bound commands and no fallthrough to a media boot. The successful old FIT and flat U-Boot pair are historical. The old initrd runs ordinary SysV hooks and is excluded. Select and build the inert PID 1 with the exact functional-baseline kernel and review pre-PID1 activity. [Boot input provenance](boot-provenance.md) · [Check-03 export](../20261203-v06-08-ffn3-uboot-check03/summary.md)
2. Select the FIT only after binding the zImage/ELF/wrapper, initrd and Linux DT hashes and exact load/entry semantics. Bound pre-LMB external staging writes, U-Boot relocation/stack/heap/control FDT, `bootm LOADOS` before payload reservation import, wrapper relocation/decompression/page tables, initrd/FDT copies, then final LMB and early Linux reservations. Keep U-Boot control FDT separate from the exact boot FDT bytes Linux observes. First RAM Linux boot keeps owner attestation absent and collects the effective FDT, clock/CCF, occupied memory and no-owner witnesses without DMA.
3. Keep SPI31 level-high as the hardware specifier `<0 31 4>`. The GIC hardware INTID is 63. Linux’s virtual IRQ is assigned by the IRQ domain and remains unset. A disabled descriptor cannot supply it. Before admission, independently resolve the exact candidate descriptor using the pinned kernel’s `of_irq_parse_one` and `irq_of_parse_and_map` path with owner admission disabled. Record GIC controller, hardware INTID, returned virq and configured trigger. Require the exact positive owner’s mapping to match its guard on startup, the immutable FDT to contain no other SPI31 consumer, and an exclusive `request_irq` with no shared flag. If the observed virq cannot be carried across the exact reviewed boot, implement and validate a contract that binds the runtime GIC domain and hwirq instead of guessing an IRQ number.
4. Only then attest the cold boot, exact effective FDT and exclusive dedicated `no-map` reserved HP0 pool with no competing DMA or IOMMU mappings. Architectural DDR `[0x00100000,0x40000000)` excludes LOWOCM aliases below 1 MiB and high OCM at `[0xfffc0000,0x100000000)`. Even within DDR no placement is inferred. Check actual no-map reservation and exact attached pool identity, exact physical/DMA translation at both ends, alignment, disjoint occupancy and the full 4 KiB page-order-6 extent of `0x40000` for the `0x29000` byte arena. Reject allocator fallback and missing pool attachment even after a zero initializer return. The staged config and DT carry no positive attestation.
5. The eventual separately authorized acceptance is one job via `w0-ffn3-one --experimental CAPTURED_A RAW_B GOLDEN_C_LE` on the exact built-in owner. Require the captured inputs and all 6,144 Golden INT32 values, one matching handler completion and terminal generation, complete DMA drain, ordered ACK/READY and PL source deassertion plus actual handler quiescence, then coherent CPU acquisition before C publication. No retry or release on uncertainty. [Existing fixed inputs and CLI](../20261204-v06-08-ffn3-linux-backend/summary.md)

## Reproduce the offline preparation

Use a fresh ignored run directory. The staged FSBL and historical XSA are byte copies of the paths listed in [boot provenance](boot-provenance.md).

```powershell
$root = (Get-Location).Path
$out = Join-Path $root 'build/w0-ram-board-preflight-repeat'
New-Item -ItemType Directory $out -ErrorAction Stop | Out-Null
Push-Location $out
try {
  $env:TEMP = $out
  $env:TMP = $out
  & 'D:/vivado/2025.2/Vivado/bin/vivado.bat' -mode batch -log bit-export.log -journal bit-export.jou `
    -source "$root/scripts/build/export_w0_ram_review_bit.tcl" `
    -tclargs "$root/build/w0-playback-reset-pipe/route/w0_routed.dcp" "$out/pl"
  if ($LASTEXITCODE) { throw 'offline bit export failed' }
} finally { Pop-Location }
python -B scripts/verification/stage_w0_ram_preflight.py ../target-linux-evidence/effective-maintenance.dtb `
  reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz "$out/linux-review"
python -B tests/dma/board/test_w0_fsbl_clock_only.py -v
python -B tests/dma/board/test_w0_ram_maintenance.py -v
python -B tests/dma/board/test_w0_maintenance_inputs.py -v
```
