# W0 playback reset distribution at 100 MHz

**Integrated routed timing passed.** Fresh full synthesis, placement and routing used Vivado 2025.2 build 6299465, Navigator `W0_ROUTE_ONLY` and `xc7z020clg400-2`. The final timing report shows `clk_fpga_0` at 10.000 ns and no failing setup, hold or pulse-width endpoints. Evidence is under `build/w0-playback-reset-pipe`.

## Starting evidence

The run-25 completion record was present, the PetaLinux VM reported `poweroff`, and local `develop` was clean at `6d91218de32c474cc6f2bb6799689b5a7d512d04`. The frozen failed checkpoint under `build/w0-dual-gate/route` has SHA-256 `bb6c78721d37d4014a09ff16e0eef1b9e2c270ca437765cf5f4f211060a24c77`. At 10 ns it had WNS −1.489 ns, TNS −57.188 ns across 65 setup endpoints, WHS +0.052 ns and THS 0.000 ns. Run-25’s narrow passing checkpoint under `build/w0-dual-gate/near-slack` has SHA-256 `30ef46710b1a05e43a159abd527bffa2a322d7f583049ddd4b3ad87b1672d6c6`, WNS +0.005 ns and WHS +0.013 ns. It establishes an existing physical implementation point for the earlier RTL.

The read-only checkpoint query collected one worst setup path per endpoint. All 65 launch from `lock_sync_reg[1]` at `SLICE_X102Y121`. Both families traverse the TX reset control, including the 211-load `tx/frames/rst_audio0` net. The launch Q has fanout one in the reported path. The path lengths, fanout and placement point to the downstream distribution. [AMD UG906 timing violations](https://docs.amd.com/r/2025.2-English/ug906-vivado-design-analysis/Timing-Violations)

| Sink family | Endpoints | Slack range (ns) | Sink placement and path logic |
|---|---:|---:|---|
| Playback MM2S output skid buffer | 42 | −1.489 to −0.184 | 37 FDRE enables for TDATA/TSTRB/TLAST and five FDRE D pins for READY/VALID controls. Slices X29–39, Y80–105. Five to six logic levels. |
| Playback XPM FIFO write control | 23 | −0.665 to −0.004 | Ten flop enables, nine flop D pins and four `RAMB18E1` write-enable pins. Slices X34–44, Y139–141 and `RAMB18_X2Y56`. Five to seven logic levels. |

The worst skid-buffer CE path had 1.233 ns of logic and 9.511 ns of routing. The branch from the synchronizer Q to the next logic took 3.780 ns, the 211-load net took 1.764 ns, and the skid CE net served 37 loads. The worst FIFO endpoint was a write-side counter D pin, with 1.770 ns of logic and 8.526 ns of routing. The extracted `baseline-paths/failing-setup.tsv` SHA-256 is `d2ffa30724044b9fc7fdfac8777fc255a19a62ed136559595029dc20334c5657`.

## Implementation and reset contract

Only the W0 playback instance takes the reset from a new ordinary register, downstream of the unmodified two-stage lock synchronizer. The combined `audio_rst || !lock_sync[1]` request asserts the register asynchronously and its first eligible 100 MHz edge releases TX. The assertion point remains the existing qualified lock signal. Release may delay playback readiness by one AXI clock. Existing software readiness polling and AXIS backpressure account for it. The playback FIFO and serializer keep their existing BCLK reset sequence. The mic side and legacy playback reset expression are preserved. No clock or timing constraint changed. [AMD UG949 high-fanout net drivers](https://docs.amd.com/r/2025.2-English/ug949-vivado-design-methodology/Replicate-High-Fanout-Net-Drivers)

The playback DataMover is reset by the PS peripheral reset, while a codec clock lock loss resets the TX sink. A stalled producer must keep VALID and payload stable until handshake or legitimate upstream reset. A sink lock-loss reset can abandon the interrupted audio epoch. A clean retry requires existing upstream stop/reset handling and rearm. This stage does not add an abort of an in-flight DataMover command or change W0 build ID `f6060002`, the matrix datapath or its IRQ contract.

RTL and directed test are in `68366ea`. The effective collaboration roles were `asr_implement` and `asr_verify`, both configured GPT-6 Luna High. Implementation touched only the two RTL source files. The verifier wrote and ran the independent directed test. The supervisor reran it and ran the established regressions and physical checks locally.

## Reproduce the offline run

Use a fresh ignored run directory. The commands below use the original run’s directory name. Set `$run` to an unused directory for a repeat. The Rev. 37 matrix DataMover XCI is read-only input with SHA-256 `6737f63d335455875062b01c5d5f47ebb4e955fb55204311dad88ae7120589ce`.

```powershell
$root = (Get-Location).Path
$run = Join-Path $root 'build/w0-playback-reset-pipe'
$xci = Join-Path $root 'build/w0-dual-gate/route/reference/matrix_mover.xci'
$vivado = 'D:/vivado/2025.2/Vivado/bin/vivado.bat'
New-Item -ItemType Directory $run -ErrorAction Stop | Out-Null
python -B scripts/verification/check_navigator_w0.py --xci $xci
if ($LASTEXITCODE) { throw 'W0 build preflight failed' }
& 'D:/iverilog/bin/iverilog.exe' -g2012 -s tb_navigator_w0_tx_reset -o "$run/directed.vvp" `
  pl/tb/audio/tb_navigator_audio_tx.sv pl/tb/audio/tb_navigator_w0_tx_reset.sv `
  pl/rtl/audio/navigator_audio_tx.sv pl/rtl/audio/audio_cdc_fifo.sv pl/rtl/audio/i2s_tx_serializer.sv
if ($LASTEXITCODE) { throw 'Directed test compile failed' }
& 'D:/iverilog/bin/vvp.exe' "$run/directed.vvp"
if ($LASTEXITCODE) { throw 'Directed reset test failed' }
python -B scripts/verification/run_navigator_audio_tx_tests.py --run-id w0-reset-pipe `
  --evidence-dir "$run/audio-baseline-evidence" --build-dir "$run/audio-baseline-build"
if ($LASTEXITCODE) { throw 'Playback regression failed' }
$env:PATH = 'D:/vivado/2025.2/Vivado/bin;C:/MinGW/bin;' + $env:PATH
python -B scripts/verification/run_matrix_raw_loader.py --sim xsim --ffn3-host-replay `
  --ffn3-output "$run/ffn3-xsim"
if ($LASTEXITCODE) { throw 'HOST/XSim FFN3 replay failed' }
Push-Location $run
try {
  $env:TEMP = $run
  $env:TMP = $run
  & $vivado -mode batch -log baseline-paths.log -journal baseline-paths.jou `
    -source "$root/scripts/verification/report_navigator_w0_setup_failures.tcl" `
    -tclargs "$root/build/w0-dual-gate/route/w0_routed.dcp" "$run/baseline-paths"
  if ($LASTEXITCODE) { throw 'Baseline DCP report failed' }
  & $vivado -mode batch -log route.log -journal route.jou `
    -source "$root/scripts/build/build_navigator_w0.tcl" -tclargs W0_ROUTE_ONLY "$run/route" $xci
  if ($LASTEXITCODE) { throw 'Navigator implementation failed' }
  & $vivado -mode batch -log routed-audit.log -journal routed-audit.jou `
    -source "$root/scripts/verification/check_navigator_w0_routed.tcl" `
    -tclargs "$run/route/w0_routed.dcp" "$run/routed-audit"
  if ($LASTEXITCODE) { throw 'Routed endpoint audit failed' }
  & $vivado -mode batch -log routed-paths-verified.log -journal routed-paths-verified.jou `
    -source "$root/scripts/verification/report_navigator_w0_setup_failures.tcl" `
    -tclargs "$run/route/w0_routed.dcp" "$run/routed-paths-verified"
  if ($LASTEXITCODE) { throw 'Routed path report failed' }
} finally {
  Pop-Location
}
```

### Lightweight simulation

- The independent reset bench and supervisor rerun both printed `PASS W0_TX_RESET stage_async_assert_sync_release lock_loss_stall accepted_old=257 accepted_new=4 serialized_new=4 total=261 status=e8000004`. It exercised startup, assertion with a stopped clock, lock acquisition/loss/reacquisition, stable VALID/data/KEEP/TLAST during backpressure and lock loss, explicit upstream reset, exact serializer handoffs and public frame count. It used the existing functional FIFO stand-in. Vendor FIFO timing and analog clock loss remain outside this simulation.
- The existing playback regression passed STOP_DRAIN, RETRY and MALFORMED_TAIL. The I²S oracle checked four frames and 256 payload samples.
- The fixed FFN3 HOST/RTL replay used Vivado XSim 2025.2. The identity words were `4d4a5631 f6060002 f6064001 00000001`. RTL rejected stale generation before new transfer. The host kept C private on bad retirement and published 6,144 exact INT32 words once on successful retirement. The private RTL C, published C and independent golden C each hash to `7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb`. This path does not exercise a physical Linux DMA channel.

## Integrated routed result

| Checkpoint | WNS (ns) | TNS (ns) | Setup endpoints failing | WHS (ns) | THS (ns) | Hold endpoints failing |
|---|---:|---:|---:|---:|---:|---:|
| Frozen failed route | −1.489 | −57.188 | 65 | +0.052 | 0.000 | 0 |
| Run-25 recovery with the earlier RTL | +0.005 | 0.000 | 0 | +0.013 | 0.000 | 0 |
| Fresh playback stage route | +0.065 | 0.000 | 0 | +0.062 | 0.000 | 0 |

All 46,736 routable nets are fully routed with zero routing errors. The final DRC counts 256 warnings/advisories and zero errors or critical warnings, with the same rule counts as the frozen route. Used resources are 19,885 LUTs, 18,903 flip-flops, 51 RAMB36, seven RAMB18 and 192 DSPs. The final reports show zero missing clocks and zero unconstrained internal endpoints. `aud_scl` and `aud_sda` still lack input and output delays.

The new worst setup path is entirely in W0 at 100 MHz, from `engine/control/path/input_path/reader/addr_reg[0]/C` to `engine/control/count_reg[8][20]/D`. Its 9.669 ns data delay divides into 5.074 ns logic and 4.595 ns routing. Worst hold is within `engine/m8/standard_weights.array_inst/matrix_array.rows[15].cols[3]`, from `acc_reg[15][3][3]/C` to `acc_reg[15][3][8]/D`. The routed DCP SHA-256 is `5929382086df8322d6c5294fb9b16421b330da0022f2945b5fd512b4933f56e6`.

Both `lock_sync` flops retain `ASYNC_REG=1` in `SLICE_X102Y108`. The separate `tx_reset_distribution/reset_out_reg` is an FDPE in `SLICE_X46Y132`, with four direct loads and no `ASYNC_REG` attribute. The routed BCLK reset input’s startpoints include the new FDPE and the playback arm GPIO. The old direct timed paths from the lock register to the playback skid CE and FIFO BRAM write pins are absent. The path audit reports the three resulting legs separately.

| Targeted routed path | Slack (ns) | Data delay (ns) | Route delay (ns) |
|---|---:|---:|---:|
| Lock stage 2 to playback reset preset, recovery | +4.561 | 4.727 | 4.097 |
| Playback reset register to playback skid CE | +4.283 | 5.248 | 4.321 |
| Playback reset register to TX FIFO RAMB18 write-enable | +4.754 | 4.606 | 3.753 |

Across all launch sources, the worst setup slack for the 81 playback skid CE pins queried is +3.587 ns. The final routed checkpoints, reports and simulation receipts are indexed by [SHA-256 relative to the run directory](run-artifacts.sha256).

Reopening the DCP traced `engine/control/irq_reg/Q` through concat `In2` to `PS7_i/IRQF2P[2]` (SPI31). The IRQ net had 20 routed nodes and the source register uses `FCLKCLK[0]` at 10.000 ns. The routed ARVALID and AWVALID traces start in `data_axi` on HP0 and `audio_data_axi` on HP1. The generated BD binds W0 MM2S and S2MM to HP0 and the playback MM2S/SG and capture S2MM/SG to HP1.

### Audio CDC and external timing

Vivado still reports 19 CDC-3 informational crossings, two CDC-6 warnings, two CDC-10 critical findings and 230 CDC-15 warnings, matching the frozen route’s categories and counts. The CDC-10 destinations remain `mic_source/capture/sample_reset_reg[0]/CLR` and `tx/bclk_reset_reg[0]/PRE`. All five 10 ns Gray-bus skew checks passed, with a worst measured skew of 0.834 ns. Placement also reports the inherited non-dedicated `adc_clock_pad` to `adc_clock_buffer` route under `CLOCK_DEDICATED_ROUTE FALSE`. The existing ADC/DAC delay budgets and CDC constraints were applied without changes. External timing and reset behavior require separate board-level evidence.
