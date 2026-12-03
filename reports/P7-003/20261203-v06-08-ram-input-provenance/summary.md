# V06-08 RAM maintenance input provenance

The preserved files support a review-only boot proposal. The manifest leaves final selections, entry addresses and physical write ranges unset. The replacement boot remains blocked and unqualified.

## Verified inputs

| Input | File-derived result |
| --- | --- |
| Preserved FSBL | ELF SHA-256 `a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f`. ARM ELF entry is zero. Its archived load extents include a high OCM zero-fill extent. These are ELF facts. The prospective loading sequence remains open. |
| PS initialization and routed XSA | XSA SHA-256 `dffd3a9d382a19a38050f6553e7fb47186f64d4fde031571d8d53556d15504a1`. Its embedded `ps7_init.c` matches the preserved FSBL project source byte-for-byte at `de789ae3b9cdbb49b4f01c5ae413517699a8925f4a757837a6e6d8919d414c48`. The preserved object and FSBL ELF agree on seven PS-init symbol sizes. The ELF also carries the source name. The linker map and exact source-to-ELF build proof are still missing. |
| HP0 | Exact XSA HWH confirms both W0 mover masters use a zero-offset 1 GiB `HP0_DDR_LOWOCM` window through HP0. Its PS DDR parameters intersect the independently documented AXI_HP DDR decode at `[0x00100000,0x40000000)`. Exclude the low aliases and high OCM as recorded in the kernel runner report. This design decode supplies no runtime placement or traffic witness. |
| Bootloader and kernel | The manifest binds the prior check-03 U-Boot audit and verifies the replacement Linux archive and members again. The standalone replacement zImage is 5,340,368 bytes and hashes to `88616c07df080da9d1e742945b6c1142302480687a98b9e3b9142207880363e8`. The historical FIT's kernel hashes to `fa3fe00edffa11d9d007430c1282bc5fae1c8e0fb905a8ff95610485d8257cd8`. A final FIT selection is pending. |

[Prior check-03 audit](../20261203-v06-08-ffn3-uboot-check03/summary.md) · [ARM kernel layout](../20261203-v06-08-ffn3-kernel-layout/summary.md) · [Architectural address evidence and exclusions](../20261203-v06-08-ffn3-kernel-runner/summary.md)

## Recoverable historical payloads

- The `audit` configuration of the historical FIT supplies a 15,545,620-byte initrd. Its inline hash verifies. The exact bytes contain two gzip/newc members. The second member replaces only `etc/inittab` and adds ttyPS0 autologin. The resulting `/init` resolves to `/sbin/init`, with runlevel 5 and the usual `rcS` path that includes mount, udev and modutils hooks. Reuse as-is does not meet the inert maintenance requirement.
- The 14,256-byte inline Linux DTB has the same bytes as the standalone file named `effective-maintenance.dtb`. It disables the W0 matrix device, leaves MMC0 and PL330 available, and carries the old bootargs and initrd reservation. The replacement kernel has MMC excluded and PL330 built in. A selected Linux DT still needs an explicit audit of device availability, startup effects and reservations. The recovered file is the historical FIT input DT. Final effective bytes after bootloader fixups remain unknown. U-Boot's appended control FDT is a separate input.

## Minimal input contract

1. Select exact FSBL/PS initialization and routed handoff identities and record the proposed source-to-ELF acceptance basis. Bind the flat U-Boot and appended control FDT with the standalone replacement zImage. Record the ordered external RAM staging and entry context, including which bytes each write touches before LMB protection.
2. Select a hash-bound inert initrd and intentional PID 1 that avoids the stock startup scripts, device probing from user space, persistent media and network activity. Pair it with a reviewed Linux input DT and exact bootargs that keep W0 and unnecessary device paths inactive. Audit early built-in kernel activity separately. Review inherited initrd addresses and reservations as historical data before setting prospective values.
3. Record an explicit volatile environment and narrow manual boot command sequence. The future FIT configuration must bind the three selected payload hashes and specify their types, compression and entry/load semantics. Future placement review must bound U-Boot relocation/heap/stack/control FDT, `bootm LOADOS` before payload-FDT reservation import, wrapper and Linux writes, final LMB and early Linux reservations from the effective Linux FDT.

The next decision is which exact inert initrd/PID 1 and Linux input DT to authorize as the replacement pair. The recovered historical files are review inputs for that decision. The choice must precede FIT construction or staging-address selection. This slice does not assemble or execute the boot chain.

## Reproduce

```powershell
$ramHistoryRoot = 'C:/Users/weiyi/AppData/Local/Temp'
$evidence = '../target-linux-evidence'
python -B scripts/verification/w0_maintenance_inputs.py "$ramHistoryRoot/asr-w0-clock100-ram-final" "$ramHistoryRoot/asr-w0-clock-p0" "$evidence/kernel-080da30-attempt1/evidence.tar.gz" "$evidence/effective-maintenance.dtb"
python -B tests/dma/board/test_w0_maintenance_inputs.py -v
```

The local GPT-6.2 Sol Medium supervisor used separate GPT-6 Luna High `asr_implement` and `asr_verify` roles. Deferred checks cover final payload selection, exact boot placement, runtime behavior and board/release qualification.

[Generated manifest](manifest.json) · [Host results](host.log)
