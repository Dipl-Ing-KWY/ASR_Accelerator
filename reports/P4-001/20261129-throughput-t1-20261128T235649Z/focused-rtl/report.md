# T1 Focused Independent RTL Verification

## Task and frozen inputs

- Task: P4-001 throughput T1 focused verification.
- Verified RTL commit: `76d38ffb023fca97944b9beb1637b5a29e4d5ae5` (`HEAD` before the test-only commit).
- Spec: `docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md`, SHA-256 `e1340d4407cc5f571a86397b0e695e6b798c22dd7c530071a050e9e564d77bbb`.
- Workflow: `docs/AGENT_DEVELOPMENT_PLAN.md` §§14–15, SHA-256 `0edb04b420514dc2f629f2a7dcabe52285b28798f4b1e179cebff13ab6d5db08`.
- RTL inputs: `compute_engine_top.sv` SHA-256 `689586091e4bbb5fbda13d21f5bcc895a10a70806ff6f78f6ca016767b0c905f`; `systolic_array.sv` SHA-256 `ebb44bb184aa349969ba95ad5e13ddb3922199812eab0ee889a814c49c0a6eae`.
- Independent test: `pl/tb/compute/tb_m8_throughput_t1.sv`, SHA-256 `b37bfcef8c41f4803d53ab0125007f318983b4c7b1339df1e5ac8ddc8bf2292c`.

## Independent expected behavior

The oracle generates unsigned A bytes and signed B bytes from deterministic coordinate formulas in the bench, then computes each of the 16 PE values in testbench integer arithmetic as `sum((A-17)*(B+3))`. It does not read DUT accumulators or derive expected values from DUT outputs. Every output is checked by tag, row-major coordinates, exact signed value, and `last`.

For a 4x4 systolic array, the specification sets the due contribution edge at accepted edge `e + M_ROWS + N_COLS - 2` (`e+6`). The cancel and invalid-MAC tests snapshot the packed physical accumulator bank immediately before that edge and require all 16 PE accumulators to remain bit-identical after the edge, with no result/response leak. Result and non-final response payloads are held under backpressure and checked for stability.

## Results

**Scope note:** this bench instantiates `WEIGHT_MODE=0` on a 4×4 array. Its PASS is W8 generic-array regression evidence only; it does not validate the W4 candidate, W4 bank architecture, or W4-specific latency. The separate W4 evidence is in [focused-w4/report.md](../focused-w4/report.md).

| Verification class | Status | Evidence |
|---|---|---|
| Focused RTL simulation | PASS | K=1, 63, 64, and K=65 across 64+1 slices; all 96 normal result elements matched the independent oracle. Cancellation and malformed-MAC due-edge all-PE checks passed. |
| Backpressure | PASS | First final result held for three cycles; non-final slice response held for three cycles; payload identity and stability checked. |
| Cancel/restart | PASS | Every PE accumulator held on the same edge the far-corner contribution was due; no terminal output leaked; a fresh tag was accepted immediately after cancel and its result matched the oracle. |
| Fault/reset recovery | PASS | Wrong MAC q at the due-commit edge held every PE accumulator and flushed result/response; sticky fault cleared on reset; a new tag completed correctly. |
| Software reference comparison | PASS | Exact per-element comparison against the independent testbench integer oracle; no tolerance. |
| Board / end-to-end / OOC | NOT_RUN | Outside this focused bench; root task runner owns the real-work replay and OOC runs. |

## Commands and evidence

Working directory: `D:\Github_Project\ASR_Accelerator-throughput-20261128T235649Z-t1`

Host simulator: Icarus Verilog / `vvp` from `D:\iverilog\bin`.

Compile command:

```powershell
iverilog -g2012 -s tb_m8_throughput_t1 -o reports/P4-001/20261129-throughput-t1-20261128T235649Z/focused-rtl/focused.vvp pl/rtl/compute/systolic_array.sv pl/rtl/compute/m8_w4_broadcast_array.sv pl/rtl/compute/compute_engine_top.sv pl/tb/compute/tb_m8_throughput_t1.sv
```

Simulation command:

```powershell
vvp reports/P4-001/20261129-throughput-t1-20261128T235649Z/focused-rtl/focused.vvp
```

Both commands exited 0. Complete compile output: `focused_compile.log`. Complete simulator output: `focused_simulation.log`. The compiled executable is `focused.vvp`.

## Scope and handoff

No product RTL was modified. The focused test was run against the exact RTL commit above. This report and the bench are the only deliverables in this assignment; the caller's real replay/OOC results remain separate. No board or external artifact was used.
