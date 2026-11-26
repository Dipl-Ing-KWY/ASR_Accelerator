# P4-001 M7 16×16 RTL handoff check

Task: 16×16 serial-load M6/M7/M8 candidate integration
Status: RTL implemented; elaboration checks passed
Input profile: `build/tests/navigator-16x16-candidate/generated/p1006_reference_constants.sv` (SHA-256 `995A50CCD9E7F138EB268B1E379738F4F3CB7D162CE4744FEC52448945323C4F`), `TILE_M=16`, `TILE_N=16`, `TILE_K=64`, `AXIS_BYTES=8`
Applicable requirements: M7 packet/layout and output ownership contracts; M8 16×16 candidate, `DSP_ROWS=12`; M6/M7/M8 integration contract. Profile remains `deployable=false`.

## Changes

- Generalized serial input word counts and RAM addressing for row-major A (16×64) and K-major B (64×16) over 64-bit AXIS. Each B read returns two 64-bit words; the reader assembles a 128-bit B vector and 128-bit A vector.
- Scaled result storage/indexes and the TX packer for 256 INT32 values, 128 output beats, and the exact 1,024-byte success count. Byte/count widths derive from the selected constants, retaining the existing 8×8 public widths.
- Selected `DSP_ROWS=12` only for the 16-row candidate; the existing 8×8 mapping selection remains unchanged.
- M6 work-response byte widening is internal to the selected tile profile; the AXIS input/output wires remain 64-bit.

## Checks

Host: Windows PowerShell, Icarus Verilog 12.0

1. 16×16 `navigator_projection_core` elaboration with the candidate generated constants and generated M6 package: exit 0. Full compiler output is in [iverilog-16x16.log](iverilog-16x16.log). Icarus emitted its known `sorry: constant selects in always_* processes are not currently supported` notices for existing control logic and `operand_reader`; no elaboration errors.
2. Existing 8×8 work-output/overlap design elaboration using `OVERLAP_LOAD=1`: exit 0. Full compiler output is in [iverilog-v1-overlap-elab.log](iverilog-v1-overlap-elab.log). This confirms the V1 overlap hierarchy still elaborates with its original constants package.

Commands and source list:

```powershell
iverilog -g2012 -s navigator_projection_core -o build/tests/navigator-16x16-candidate/m7-rtl-elab.vvp build/tests/navigator-16x16-candidate/generated/p1006_reference_constants.sv build/tests/navigator-16x16-candidate/control/m6_control_params_pkg.sv pl/rtl/control/axil_frontend.sv pl/rtl/control/register_file.sv pl/rtl/control/work_validator.sv pl/rtl/control/work_sequencer.sv pl/rtl/control/event_irq.sv pl/rtl/control/control_counters.sv pl/rtl/control/accelerator_control_top.sv pl/rtl/compute/systolic_array.sv pl/rtl/compute/compute_engine_top.sv pl/rtl/dataflow/tile_ram.sv pl/rtl/dataflow/operand_reader.sv pl/rtl/dataflow/m7_projection_feed.sv pl/rtl/dataflow/result_store.sv pl/rtl/dataflow/axis_tx_packer.sv pl/rtl/dataflow/m7_projection_work.sv pl/rtl/integration/navigator_projection_core.sv

iverilog -g2012 -s tb_m7_projection_work -P OVERLAP_LOAD=1 -o build/tests/navigator-16x16-candidate/m7-v1-overlap-elab.vvp model/prepared/20261123-navigator-8x8-reference/reference_constants.sv pl/tb/dataflow/tb_m7_projection_work.sv pl/rtl/dataflow/m7_projection_feed.sv pl/rtl/dataflow/m7_projection_feed_overlap.sv pl/rtl/dataflow/tile_ram.sv pl/rtl/dataflow/operand_reader.sv pl/rtl/dataflow/result_store.sv pl/rtl/dataflow/axis_tx_packer.sv pl/rtl/dataflow/m7_projection_work.sv pl/rtl/compute/compute_engine_top.sv pl/rtl/compute/systolic_array.sv
```

Functional 16×16 simulation, independent numeric comparison, synthesis, Vivado and board checks were not run in this implementation handoff; those remain with the assigned verifier/integration flow. No specification ambiguity was encountered within the assigned candidate layout.

## RTL source hashes

SHA-256, in the assigned file order:

| File | SHA-256 |
|---|---|
| `pl/rtl/dataflow/m7_projection_work.sv` | `631ED47497174B195696B826FFE82A3FEE4A250EFAA06CD1582CDDA0819B8DA8` |
| `pl/rtl/dataflow/m7_projection_feed.sv` | `481F547D3A0989180F4F1781539B769D517294E19A7D450B9F15A8206D158A91` |
| `pl/rtl/dataflow/tile_ram.sv` | `F4F7E872E52124438A3609623D7211F0F896C649B30DBE0738ABA0FC078838F5` |
| `pl/rtl/dataflow/operand_reader.sv` | `5DA8DA0B40C3CD3A44A68529FE785EEC785575926BF36A0733BCC4D364DF1F18` |
| `pl/rtl/dataflow/result_store.sv` | `3BF6F9242B5B44805D09DE517DA7B125601105F8824D72424247678315A1EEE4` |
| `pl/rtl/dataflow/axis_tx_packer.sv` | `4089BF02DE8A966E5157DB6B3F8CC893CCA76F543E9B37C993B7CC3DA089A75F` |
| `pl/rtl/integration/navigator_projection_core.sv` | `0972533CB100E47723175257A68F37C94DF265134D126E2A4E9BDAF6A5EF9647` |
