# V06-08 FFN3 offline route and kernel link

Starting checkout `608b6b1de0665f65046c5f8017aa5ab7ed2f1e1c`. This is the fixed INT8 W0 experimental profile with BUILD `0xf6060002`. These gates do not cover PS boot evidence, device admission, physical IRQ delivery, HP0 pool placement, DMA or audio operation on the board.

The configured GPT-6.2 Sol Medium supervisor ran the implementation and kernel link jobs and checked the artifacts. The GPT-6 Luna High implementation role authored the guest kernel runner. The separate GPT-6 Luna High verification role reviewed the route contract and authored the checkpoint audit.

## Reproduce the 100 MHz route

Run on the Windows host with Vivado 2025.2 build 6299465. Use the existing archived Navigator BD and the Rev.37 DataMover XCI with SHA-256 `6737f63d335455875062b01c5d5f47ebb4e955fb55204311dad88ae7120589ce`. From the checkout, set `$xci` to that read-only XCI and `$work` to a new ignored work directory. Launch from `$work` to keep Vivado temporary files and logs in the isolated checkout. The route entry itself creates the new `route` directory.

```powershell
python -B scripts/verification/check_navigator_w0.py --xci $xci
$root = (Get-Location).Path
$vivado = 'D:/vivado/2025.2/Vivado/bin/vivado.bat'
$env:TEMP = $work
$env:TMP = $work
Push-Location $work
& $vivado -mode batch -log route.log -journal route.jou -source "$root/scripts/build/build_navigator_w0.tcl" -tclargs W0_ROUTE_ONLY "$work/route" $xci
& $vivado -mode batch -log routed-audit.log -journal routed-audit.jou -source "$root/scripts/verification/check_navigator_w0_routed.tcl" -tclargs "$work/route/w0_routed.dcp" "$work/routed-audit"
Pop-Location
```

The first sanctioned route finished with all 46,711 routable nets routed and zero routing errors. The generated PS7 XDC explicitly sets `create_clock -name clk_fpga_0 -period "10"` at `PS7_i/FCLKCLK[0]`. The routed checkpoint has SHA-256 `bb6c78721d37d4014a09ff16e0eef1b9e2c270ca437765cf5f4f211060a24c77`. The W0 MMIO RTL input carrying BUILD `0xf6060002` has SHA-256 `caa8c8a1834718e07a40bef63f562f9f523909443cfbd2d201ed3a0222c1135e`.

The initial 10 ns setup check failed. WNS/TNS were −1.489/−57.188 ns (65 endpoints), while WHS/THS were +0.052/0.000 ns. The worst path from `lock_sync_reg[1]` to the playback DataMover skid-buffer output register clock-enable had 10.744 ns data delay, including 9.511 ns routing delay. The design used 19,880 LUTs, 18,896 FFs, 51 RAMB36, 7 RAMB18 and 192 DSPs. The default DRC deck reported warnings and advisories, including the inherited clock-placement warning and capped BRAM asynchronous-control reports. It reported no errors or critical warnings. `check_timing` found zero missing clocks and zero unconstrained internal endpoints. Both missing input and output delays were on `aud_scl` and `aud_sda`.

A bounded AggressiveExplore post-route attempt reached an interim −1.405 ns. It was stopped before saving a candidate checkpoint. The original route and reports remain intact.

The incremental recovery starts from the fresh `route/w0_routed.dcp`. It clears placement and routing, then uses the earlier e39db1d 100 MHz checkpoint (SHA-256 `c41c8eae7a37d3c060a2ae284d6ed0d7811dfbfec41b44d6cf442351debb791b`) as a physical reuse reference. The second placement and route use the new netlist and the same constraints. Use `$reference` for the older read-only checkpoint and launch from `$work` as above.

```powershell
& $vivado -mode batch -log incremental.log -journal incremental.jou -source "$root/scripts/build/physopt_navigator_w0_routed.tcl" -tclargs "$work/route/w0_routed.dcp" "$work/incremental" $reference
& $vivado -mode batch -log final-audit.log -journal final-audit.jou -source "$root/scripts/verification/check_navigator_w0_routed.tcl" -tclargs "$work/incremental/w0_routed.dcp" "$work/final-audit"
```

The incremental route connected all 46,717 routable nets with zero routing errors. WNS/TNS were −0.451/−15.685 ns (131 endpoints), WHS/THS were +0.052/0.000 ns, and there were zero unconstrained internal endpoints or missing clocks. The worst path is now W0 `reader/addr_reg[0]` to `count_reg[8][24]` (RD stall), with 25 logic levels including 17 CARRY4 cells. Its data-path delay was 10.406 ns. The integrated design used 19,882 LUTs, 18,923 FFs, 51 RAMB36, 7 RAMB18 and 192 DSPs. DRC reported only warnings and advisories.

On this checkpoint, the verifier traced `engine/control/irq_reg/Q` as the sole leaf driver through `accel_irq/In2[0]` to PS7 `IRQF2P[2]` (level-high SPI31 in the matching BD/DT contract). It counted 9,070 W0 engine and mover registers on the PS7 `FCLKCLK[0]` 10 ns clock, including the IRQ register. Routed HP0 AR/AWVALID sources are in `data_axi`, while HP1 AR/AWVALID sources are in `audio_data_axi`. The sanctioned BD checks bind W0 MM2S/S2MM to HP0 and audio capture/playback to HP1. The incremental checkpoint SHA-256 is `2b655b3d4d964c95bc9cd06133c8cb8e19ce51abc005babd654da480feacda11`. [Routed endpoint trace](incremental.endpoints.txt)

### Recovered 100 MHz checkpoint

AggressiveExplore post-route optimization on the incremental checkpoint **passed** 10 ns setup and hold with WNS +0.005 ns, WHS +0.013 ns, TNS and THS 0.000 ns, and zero failing endpoints. All 46,729 routable nets routed with zero routing errors. The positive margins are 5 ps and 13 ps. This pass kept the synthesized RTL inputs, clock definitions and timing exceptions. It used the tool's physical placement and logic transformations.

```powershell
& $vivado -mode batch -log near-slack.log -journal near-slack.jou -source "$root/scripts/build/physopt_navigator_w0_routed.tcl" -tclargs "$work/incremental/w0_routed.dcp" "$work/near-slack"
& $vivado -mode batch -log near-audit.log -journal near-audit.jou -source "$root/scripts/verification/check_navigator_w0_routed.tcl" -tclargs "$work/near-slack/w0_routed.dcp" "$work/near-audit"
```

The recovered checkpoint audit found the same IRQ register, concat In2 and PS7 SPI31 route, with the driving register on `FCLKCLK[0]` at 10 ns. The physical queries confirmed HP0 from `data_axi` and HP1 from `audio_data_axi`. Utilization was 19,891 LUTs, 18,923 FFs, 51 RAMB36, 7 RAMB18 and 192 DSPs. DRC reported 256 warnings/advisories in total and zero critical warnings/errors. There were zero unconstrained internal endpoints or missing clocks. [Routed endpoint trace](recovered.endpoints.txt) · [Final report hashes](recovered-reports.sha256)

| Recovered artifact under `build/w0-dual-gate/near-slack` | SHA-256 |
|---|---|
| `w0_routed.dcp` | `30ef46710b1a05e43a159abd527bffa2a322d7f583049ddd4b3ad87b1672d6c6` |
| `timing.rpt` | `11f9bf054bcf3bf101dffb45895b6a11b6b7084586f649cb9defe41ba203c038` |
| `route.rpt` | `1e0753a204a472168346b7d63a1925f33fec52cd705da9b53295351b6b7cfd39` |

### Audio scope

The preserved board constraints are `sys_clk` 20 ns, `adc_bclk` 300 ns, falling-edge ADC input delay max/min 40/−2 ns and DAC delay 40/−5 ns. The five 10 ns Gray-bus skew constraints passed on the incremental checkpoint. The worst measured skew was 0.874 ns. Placement flagged the inherited non-dedicated ADC clock path from `adc_clock_pad` to `adc_clock_buffer` in the context of the existing `CLOCK_DEDICATED_ROUTE FALSE` setting. The two CDC-10 findings remain on the combined reset entering the capture `sample_reset` chain and the combined FIFO/reset control entering playback `bclk_reset`. Both chains use asynchronous assertion and destination-clock release. The SCL/SDA inputs have two-stage synchronizers in `es8388_capture_init` and the outputs are open-drain. External electrical timing and glitch-free reset assertion remain open. No new I/O delays or reset waivers were added.

The recovered checkpoint met all five 10 ns Gray-bus skew constraints. The worst routed skew was 0.874 ns. It still reports the two CDC-10 reset findings and missing input and output delays on `aud_scl` and `aud_sda`.

## Reproduce the stock-config ARM built-in

Run after Vivado exits. The Windows wrapper checks that the registered PetaLinux VM is already powered off, starts it headlessly and uses the existing SSH key plus pinned host key on the loopback forwarding port. All source staging and Kbuild output use a fresh private guest directory. It exports evidence and requests graceful ACPI shutdown, then confirms poweroff.

```powershell
pwsh -NoProfile -File scripts/build/run_w0_ffn3_builtin_vm.ps1 -RunId gate01
```

The guest runner verifies the exact Linux commit `31626ef92ff11f9d3dee01926720572666fcc65a`, Git tree `607884f247b13d53e06d949b32a32afccd4a4c49`, and the original board config SHA-256 `486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486`. It compiles actual owner and file operations objects and targets only `vmlinux`. It compares resolved and embedded config, captures generated config and verifies owner and endpoint symbols in the ELF and map. The original board config has `CONFIG_OF_OVERLAY=y`. The current owner retains that setting and rejects admission on an overlay-capable kernel before acquisition of MMIO, pool or IRQ. The link leaves the board-attestation include and opt-in empty. This avoids changing the functional config or pretending a test identity authorizes resources.

Lightweight HOST checks passed the W0 Linux session (28 cases) and IRQ register transaction (15 fail-closed cases). Bash syntax, guest job-limit rejection, and the PowerShell and Tcl syntax checks passed before the target runs.

The first guest attempt found prepared artifacts with the pinned config and Module.symvers hashes. The actual ARM compile rejected an incorrect session-helper name and use of the void SHA-256 helper in an expression. Both target-only issues were corrected. The failed run exported its logs and confirmed normal VM poweroff. See `build/ffn3-builtin-gate01/build.log`.

The corrected `gate02` run **passed** with `LD vmlinux` and eight required linked symbols in the ELF and System.map. The output is ELF32 ARM EXEC and reports `6.12.40-xilinx-g31626ef92ff1`, GCC 13.4.0 `arm-amd-linux-gnueabi`. The board, resolved and embedded configs match byte-for-byte. The prepared `kernel-build-artifacts` copy used the pinned target Module.symvers (SHA-256 `5ecd00489905f2c56a59cfa9ed4ee1b97ee5928b157de9a6d3b9be1e45b4ee96`). The stock config retains modules, OF overlays and IOMMU framework support. No attestation was supplied.

| Retained evidence | SHA-256 |
|---|---|
| `vmlinux` in the private guest output | `65f9cfe638807536c97426c9db2a9e19d439a3a64d968d2507693316646e113a` |
| `System.map` | `6be1070b1740b835f3aa75b6b901ca87c23385f0c1b059794b3f0f328630c630` |
| `owner.symbols` | `311cb7be3cdf5ecc9a42e60ca7e6b6d902e80acc060fc68b5b226d39702d6648` |
| `build/ffn3-builtin-gate02/evidence.tar.gz` | `67a51d3ef23431d6f3fd1d41da71891710e5b9267b2e7907ff28421a5baf0c09` |

All 67 staged driver/include input hashes were independently compared with the checked-out files. The build recipe exports the actual pinned GIC callback text as well. It confirms the PENDING, ACTIVE and MASKED cases and the default `-EINVAL`. The PetaLinux VM completed graceful poweroff before the next Vivado process started. [Build identity](kernel.manifest.txt) · [Linked owner symbols](kernel.owner.symbols)
