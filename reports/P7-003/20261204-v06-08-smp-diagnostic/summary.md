# Direct SMP diagnostic bundle and Vivado 2025.2 preflight

**Komma's next step is the corrected read-only `--preflight` at the existing FSBL halt.** The previous log `ps-entry.preflight.20261204-212131443.log` records `unknown or ambiguous address space "AP0": must be PA`. The SMP supplement never ran. Preserve that evidence and leave CPU1 under ordinary Linux control.

Vivado 2025.2's installed `scripts/xsdb/xsdb/xsdb.tcl` (SHA-256 `0b5f6b92455330b3ef2491984f327f49d2e49dea79bd5387c8ed14249247ff09`) maps `mrd -arm-ap 0` to `AP0` and resolves the address space against the *current* target. The Cortex-A9 target exposed PA. The native help directs MEM-AP use to an APU target. The new preflight selects Cortex-A9 #0, uses explicit `PA` for the translation-table and shared PS reads, and uses the selected core's default context for the FSBL instruction and private SCU/L2 reads. It compares TTBR0/TTBCR/DACR and the pinned low and private-area identity descriptors before evaluating the CPU reset map. It requires the actual two-core SCU map, known board/part, JTAG latch, expected FSBL instructions and pre-entry state, nominal clock, normal DDR and no CPU hardware reset or clock hold. A missing register or unreadable private SCU view stops the procedure. No DAP reading can substitute for the private-core checks. Neither the old write modes nor the old AP0 preflight are part of this procedure.

```powershell
# Komma only after reviewing the diff. Confirm the same exclusive JTAG session and SD absent.
$script = 'scripts/verification/w0_smp_readonly_2025_2.tcl'
$hashes = @(
  '796fadf42f39dc68452e82ca2932ccb315224f5f5f67089e57d7c1e2b7ad9c37' # Git LF
  '6e950f2b07b17d9a515c94b74f80fe5a3ba6bceb1b6f977ca223452caa932758' # Windows CRLF
)
if ((Get-FileHash -LiteralPath $script).Hash -notin $hashes) { throw 'SMP probe hash mismatch' }
$stamp = Get-Date -Format yyyyMMdd-HHmmssfff
& 'D:/vivado/2025.2/Vivado/bin/xsdb.bat' $script --preflight --sd-absent 2>&1 |
  Tee-Object "build/w0-ram-board-preflight/smp-preflight-2025-2.$stamp.log"
if ($LASTEXITCODE) { throw 'Preflight stopped. Leave the existing halt untouched.' }
```

`OBSERVED_SMP_PREFLIGHT_ONLY launch_unqualified` records the successful read-only gate. The prior [SMP reset-vector and geometry review](../20261204-v06-08-direct-smp-review/summary.md) still governs the two-core entry. A launch decision also needs the CPU0-only cleanup and final ARM entry sequence reviewed for this exact same halt with no CPU1 debugger hold, and exclusive use of the advertised DDR bank with inherited watchdog and DMA quiescence. The old CPU0 step script has a CPU1 containment prerequisite and must not be used. The existing tail instructions can be reused after a separate bounded CPU0-only sequencing review. No payload transfer or launch is part of this preflight.

## Exact staged inputs and post-boot observations

| Ignored artifact under `build/w0-smp-diag-review-03` | Bytes | SHA-256 |
|---|---:|---|
| `zImage` | 5,070,032 | `8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59` |
| `direct-smp-diag.dtb` | 14,557 | `1867774484b19fe1b21a9a1a99130108c92b756beb196ee56fe4bab6117e3e74` |
| `initrd.cpio.gz` | 1,321 | `bb2b5d42ae6fab7e04bbaeb9428b3a79b28d164ea52e98e15784ce991177f344` |
| Extracted `init.arm` | 2,212 | `e2b7cde9c620166db2228efae9c561b87d7235fb50e6c53dfba0db757dc00ca9` |

The kernel bytes are unchanged. The DT retains both CPUs, the exact SMP bootargs, input clock provider and disabled W0/storage/DMA/network policy. The only change from the prior staged SMP DT is the enlarged exact initrd extent `[0x0b010000,0x0b010529)`. The wrapper, FDT, final Image/BSS and secondary entry remain bounded by the previous SMP geometry. No DDR pool is selected. ARM `readelf` verified EABI5, entry `0x101d0`, one RX LOAD, a non-executable stack and no dynamic interpreter. Independently installed Windows bsdtar listed exactly `dev`, `proc`, `sys`, `dev/console` (character 5,1) and `init`, and streamed `init` byte-for-byte back to the verifier.

PID 1 mounts only procfs and sysfs with read-only, nosuid, nodev and noexec flags. It compares the bytes read from `/proc/cmdline` and online sysfs, sequentially pins to CPU0 and CPU1, reads back each singleton affinity mask and requires 4,096 matching `getcpu` samples on each core. It then restores both-core affinity, rechecks `0-1`, makes one nonblocking write to inherited console stdout and idles. A complete block in the same UART stream as the pinned kernel's CPU1 startup and two-CPU SMP message is the acceptance witness. A missing or partial write cannot count.

```text
ASR_SMP_DIAG_BEGIN v=1
CMDLINE=console=ttyPS0,115200 earlycon rdinit=/init ip=off
CPU_ONLINE=0-1
CPU_AFFINITY cpu=0 observed=0 iterations=4096
CPU_AFFINITY cpu=1 observed=1 iterations=4096
ASR_SMP_DIAG_DONE online=0-1
```

Only after that future same-boot serial witness, the same hashed Tcl has a separate `--linux-clock --sd-absent` invocation. Use the same command form with a new log name and route it to the explicitly selected APU target. It reads only the JTAG latch and PS SLCR clock words via MEM-AP, checks two equal snapshots and the clock predicate, and never halts either core. The expected line starts `OBSERVED_FCLK0_PS_REGISTER_ONLY target=APU space=AP0`. Keep that raw line with the same-session `FSBL_STATE` and serial capture. If the deployed APU memory space is unavailable, stop and retain the error. This measures register state for a nominal 100 MHz calculation. It neither samples CCF nor measures the physical frequency. The earlier CCF receipt checker is for the earlier profile and cannot establish this separate register observation.

## CCF recovery and test scope

VirtualBox reported `VMState="poweroff"`. No guest was started. The Windows export has the exact resolved config, autoconf, map, ELF and zImage but lacks the prepared module interface. The old runner left the exact private tree at `/home/ubuntu/asr-ffn3-builtin-ram-linux-02/review/out` and its log records `MODPOST vmlinux.symvers`. Recovery is plausible if that guest directory persists. Its contents cannot be confirmed while the guest stays off. The stock `Module.symvers` hash `5ecd00489905f2c56a59cfa9ed4ee1b97ee5928b157de9a6d3b9be1e45b4ee96` is a prior prepared *input*, so do not equate it with the private kernel's output. A later authorized read-only recovery can inspect `out/.config`, `out/include/generated/autoconf.h`, `out/include/config/kernel.release`, `out/vmlinux.symvers`, `out/Module.symvers` if present, the matching source tree and Kbuild tools. Pair the config and vmlinux hashes against this export first. This is separate from the first CPU/PS-register acceptance and requires no kernel or module build now.

```powershell
$arm = 'D:/vivado/2025.2/Vivado/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-'
python -B scripts/verification/stage_w0_smp_diag.py build/ffn3-builtin-ram-linux-02 build/w0-ram-board-preflight/identity/clock-only-fsbl.elf build/w0-smp-diag-repeat --cross-prefix $arm
python -B tests/dma/board/test_w0_smp_readonly_2025_2.py -v
gcc -O2 -Wall -Wextra -Werror -o build/w0-smp-diag-host-test.exe tests/dma/board/w0_smp_diag/test_init.c
& build/w0-smp-diag-host-test.exe
python -B tests/dma/board/test_w0_direct_smp_review.py -q
python -B tests/dma/board/test_w0_direct_ram_entry.py -q
```

Five Tcl transport tests passed, including independent CPU-context AP0 rejection and no fallback when the SCU CPU path is unavailable. Six cases exercised the same PID 1 witness logic with native syscall doubles. Four existing direct SMP cases and six range cases also passed. A repeat build matched all five payload and manifest hashes, and the ten report hashes were verified. The configured GPT-6 Luna High verifier independently reviewed the transport and available kernel export. The GPT-6 Luna High implementation role provided a static pthread draft. The supervisor reduced it to the freestanding sequential-affinity implementation to keep the archive, syscall surface and failure path small. ARM compilation and independent archive inspection are actual. PID 1 instructions were not emulated or executed, and the debugger scripts were tested only with Tcl doubles. No hardware, serial, JTAG, PL, DMA or SD access or VM startup occurred.
