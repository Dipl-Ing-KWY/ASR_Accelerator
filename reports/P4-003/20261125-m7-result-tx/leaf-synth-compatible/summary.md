# M7.S05/S06 leaf rerun — synthesis-compatible snapshot

**Status: PASS.** Reran the complete independent leaf suite on the final live sources after the explicit input-wire declarations and zero-extended pair-base change. No testbench changes were made for this rerun; the prior continuous-valid/payload-toggle regression remains included.

## Frozen identity

The workspace has no Git metadata. Executed copies of both RTL leaves, the testbench, governing specs, and independent oracle are in [snapshot/](snapshot/), with SHA-256 identities in [snapshot/sha256.txt](snapshot/sha256.txt). The live RTL and testbench matched the frozen copies after execution; see [raw/post-run-source-identity.txt](raw/post-run-source-identity.txt).

| File | SHA-256 |
|---|---|
| `result_store.sv` | `AF70AAA1CD5E7F9B457D6ED0BF12AE3211F2FDD0173B5FDA09F4D3E718643585` |
| `axis_tx_packer.sv` | `B3C76BD2133D3B9E50E8D3039083951F8281D7C97624CF70ED3C5D763C509F1C` |
| `tb_m7_result_tx.sv` | `B555B556E0E23311F61C4EB67AF3910098E292BA91A1EEE232481A09FBBCA0C3` |

The store now declares each input port as `input wire logic` and computes `pair_base = {1'b0, rd_pair_addr, 1'b0}` explicitly. The packer input ports also use explicit `wire logic` declarations.

## Execution and results

Working directory: `D:\Github_Project\ASR_Accelerator`. Simulator: Icarus Verilog 12.0 development build. Exact commands, versions, exit codes, and raw logs are in [raw/](raw/).

```powershell
iverilog -g2012 -s tb_m7_result_tx -o build/pl/m7_result_tx/synth-compatible.vvp reports/P4-003/20261125-m7-result-tx/leaf-synth-compatible/snapshot/result_store.sv reports/P4-003/20261125-m7-result-tx/leaf-synth-compatible/snapshot/axis_tx_packer.sv reports/P4-003/20261125-m7-result-tx/leaf-synth-compatible/snapshot/tb_m7_result_tx.sv
vvp build/pl/m7_result_tx/synth-compatible.vvp
```

Compile exit `0`, simulation exit `0`. All directed scenarios pass: six shapes, the continuous-valid pending-write/payload-toggle check, five malformed results, commit/read/output packing, AXIS stalls, and pending-write/read plus stalled-beat cancellation. Aggregate: `188` checks, `7` transactions, `18` stall cycles, `5` bad cases, and `4` cancellation cases.

This is still a synthetic leaf test. It does not cover M7 work-controller final-slice gating, integrated M7/M8 behavior, synthesis, or board execution.
