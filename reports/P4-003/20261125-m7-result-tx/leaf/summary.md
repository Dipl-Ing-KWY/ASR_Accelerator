# P4-003 M7.S05/S06 offline leaf verification

**Status:** directed RTL leaf simulation PASS for the frozen snapshot below. This report covers only `result_store` and `axis_tx_packer`; it does not claim M7/M8 integration or deployment readiness.

## Independent oracle and frozen identity

The row-major result queue, commit timing, pair order, partial-pair zero fill, AXIS framing, stall stability, and cancel expectations were recorded in [oracle.md](oracle.md) before RTL source inspection. Synthetic values are `tag ^ (32'h9e3779b9 * (index+1)) ^ (32'h01020304+index)` and are not a model Golden.

The repository has no Git metadata (`NO_GIT_METADATA`). The executed sources are frozen in [snapshot/](snapshot/) and listed in [snapshot/sha256.txt](snapshot/sha256.txt):

- `result_store.sv`: `76762AC0B759834446A7D1C8156859D7E30CC2EDEB4362E7579C5402ECD419BD`
- `axis_tx_packer.sv`: `738D6C31D8EF10541D894BFB6344323980283D79BF86A111BA2C4828FE5E25B7`
- `tb_m7_result_tx.sv`: `291F6AD390A971743874B7F9AA0AD54001F1F8841EE0EF7F133A965DD9980B78`

The live files matched those snapshot hashes after the run. Frozen specification hashes are included in the same manifest; the primary result-TX specification hash is `5D2BBE4E532B8036B91002D67EAAB512A14D6C4C8BBAF581E39988137A3989E0`.

## Results

| Acceptance item | State | Evidence |
|---|---|---|
| S05 row-major tags/coordinates/last, received versus committed boundary, pair reads | PASS | Six shapes; 181 total scoreboard/assertion checks |
| S05 bad tag, row, column, early last, missing final last | PASS | Five separate malformed handshakes faulted, suppressed completion, and drained |
| S06 pair ordering, keep/last, odd final high-half zero, byte count, final done | PASS | Six shapes, including 1×1 and 8×8 |
| AXIS stall payload stability, including stalled final beat | PASS | 18 held cycles across shape cases |
| Cancel with pending S05 write and pending S05 read response | PASS | Both canceled without output completion |
| Cancel while AXIS beat is stalled, then drain | PASS | PASS with `TREADY=0` during cancel, followed by drain |
| Cancel and `TREADY` on the same edge | PASS | Promised odd final beat transferred and counted as 4 bytes; no `tx_done` |
| M7 work-controller/final-slice response gate and fault-barrier integration | NOT_RUN | Parent Agent owns M7/M8 integration replay |
| Synthesis, timing, FPGA board, real-model Golden | NOT_RUN / N/A | Outside this offline synthetic leaf run |

Shapes: `1×1` (one odd word), `1×8` (even), `2×3` and `3×2` (even partial dimensions), `3×3` (odd partial pair), `8×8` (maximum 64 words). The final beat was stalled in the 1×1 case; multi-cycle stalls were also exercised on larger shapes.

## Commands and logs

Working directory: `D:\Github_Project\ASR_Accelerator`. Simulator: Icarus Verilog 12.0 development build (`s20150603-1539-g2693dd32b`).

```powershell
iverilog -g2012 -s tb_m7_result_tx -o build/pl/m7_result_tx/tb.vvp reports/P4-003/20261125-m7-result-tx/leaf/snapshot/result_store.sv reports/P4-003/20261125-m7-result-tx/leaf/snapshot/axis_tx_packer.sv reports/P4-003/20261125-m7-result-tx/leaf/snapshot/tb_m7_result_tx.sv
vvp build/pl/m7_result_tx/tb.vvp
```

Compile exit code `0`; simulation exit code `0`. Icarus emitted one `sorry` diagnostic for constant selects in an `always_*` process and stated it included all bits; simulation completed successfully. Exact command record and complete raw output are in [raw/commands.txt](raw/commands.txt), [raw/compile.log](raw/compile.log), [raw/simulation.log](raw/simulation.log), with tool versions in `raw/*-version.txt`.

## Limits

This is deterministic directed simulation, not random regression, coverage closure, synthesis, timing, board, or integrated M6/M7/M8 acceptance. The leaf test connects the two specified blocks directly; it does not verify the work controller's final-slice ready gate or system-level first-fault reporting.
