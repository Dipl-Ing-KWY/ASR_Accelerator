# T1 W4 Candidate Focused Verification

## Frozen target and setup

- Requirement: P4-001 T1 W4 bank precision, fault/cancel edge behavior, and restart.
- Verified product RTL snapshot: `76d38ffb023fca97944b9beb1637b5a29e4d5ae5` (all RTL file hashes below match that commit).
- Prior test/evidence commit in this worktree: `2838ebaa742d2a1c91987a1045095b5e01eaa205`.
- Normative specs: `docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md` and `docs/spec/implementation/M8_W4A8_BROADCAST_CANDIDATE.md`.
- W4 candidate spec SHA-256: `237f58f3ee0a8750c9bf93514cc30650b5ef30e6d4b1dd9302c9869e5bfb5009`.
- RTL: `compute_engine_top.sv` SHA-256 `689586091e4bbb5fbda13d21f5bcc895a10a70806ff6f78f6ca016767b0c905f`; `m8_w4_broadcast_array.sv` SHA-256 `515941f22e0cd0f6abe9089985420dbd05e91efacfcacc30dc6e8bfdecd77f47`; `systolic_array.sv` SHA-256 `ebb44bb184aa349969ba95ad5e13ddb3922199812eab0ee889a814c49c0a6eae`.
- Testbench: `pl/tb/compute/tb_m8_t1_w4_bank.sv`, SHA-256 `4f3e748d90ec5067aa79e3a388c61a9ff54838dc89b30d80f3c3f7a8a7028326`.
- Explicit parameters: `M_ROWS=16`, `N_COLS=32`, `WEIGHT_MODE=2`, `W4_EXTRA_PIPELINE=1`, `W4_TILE_PIPELINE=1`, `DSP_ROWS=8`, `W4_CTRL_BANK_ROWS=4`, `W4_CTRL_BANK_COLS=8`. This creates a 4×4 grid of 4×8 physical accumulator banks, with 8 DSP rows and 8 LUT rows.
- Simulator: Vivado XSim 2025.2.

## Independent oracle and checks

The testbench derives A bytes and signed W4 values from deterministic row/column/K formulas, sign-extends each W4 value into the M8 byte input, and independently accumulates `(A-17)*signed_weight` in integer arithmetic. The reference calculation is inline in the testbench and does not inspect DUT accumulators or use DUT outputs to form expected values.

K=1 uses the full 16×32 valid extent, checks all 512 row-major outputs, and exercises all sixteen 4×8 accumulator banks. K=63 and K=64 use a 5×9 valid partial extent. K=65 is split into 64+1 with a non-final response stall and a final output stall. Output identity, order, value, and `last` are checked exactly; the first result and the non-final response are each held for three cycles and checked stable.

For each edge-injection test, an accepted legal vector is positioned so its W4 contribution is due at the `E+3` edge (`W4_EXTRA_PIPELINE=1`). The test snapshots `dut.acc_values` before that edge and checks the entire 16×32 physical accumulator vector after the edge. Cancellation and each independent malformed MAC field (tag high bits, slice high bits, q high bits, and invalid W4 sign-extension lane) must leave every PE unchanged, suppress result/response, and enter fault/quiescent state as applicable. A new tag completes immediately after cancel; reset clears fault and a new tag completes after the malformed-MAC cases.

## Results

| Verification class | Status | Result |
|---|---|---|
| XSim compile/elaboration | PASS | SV sources compiled and a snapshot elaborated with 1 ns/1 ps resolution. |
| W4 arithmetic and output protocol | PASS | 737 outputs matched the independent integer oracle exactly; covers full 16×32 K=1, partial K=63/64/65, stalls, and restart. |
| Same-edge cancel suppression | PASS | All 512 physical accumulator values unchanged at the due edge; no stale output/response; fresh tag succeeded. |
| Same-edge malformed MAC suppression | PASS | Tag/slice/q high-bit and malformed W4-lane cases each preserved all 512 accumulator values at due edge and flushed transaction outputs. |
| Reset recovery after fault | PASS | Sticky fault cleared and new work completed with exact outputs. |
| Icarus | NOT_RUN to completion | The full 16×32 candidate run was stopped after excessive simulator runtime; XSim is the canonical run. No Icarus result is claimed. |
| Board / full-work replay / OOC | NOT_RUN here | Owned by the parent task runner. |

## Testbench diagnosis

Early XSim attempts reported `expected=x` from the initial nested automatic-function/task oracle implementation, while the DUT result and direct A/W diagnostic values were known. This was an oracle-side testbench issue, not a product RTL failure. The oracle was rewritten as an explicit integer calculation with inline independent formulas for A and signed W4. The final XSim run passed all 737 exact comparisons. No RTL was edited during diagnosis.

## Commands and logs

Working directory: `D:\Github_Project\ASR_Accelerator-throughput-20261128T235649Z-t1`.

```powershell
xvlog -sv pl/rtl/compute/systolic_array.sv pl/rtl/compute/m8_w4_broadcast_array.sv pl/rtl/compute/compute_engine_top.sv pl/tb/compute/tb_m8_t1_w4_bank.sv
xelab tb_m8_t1_w4_bank -s t1_w4_snapshot -timescale 1ns/1ps
xsim t1_w4_snapshot -runall
```

All three commands exited 0. `xvlog.log`, `xelab.log`, and `xsim.log` contain the complete command outputs. The XSim log ends with `$finish` at 10,556 ns and `checked_results=737`.

## Relationship to the first focused test

The original 4×4 `tb_m8_throughput_t1.sv` instantiates `WEIGHT_MODE=0`; it remains useful as a W8 regression for the generic array, but it is not W4 candidate evidence. This W4-specific fixture closes that scope gap with explicit W4 mode, extra contribution register, descriptor precheck, mixed DSP/LUT rows, full 16×32 geometry, and 4×8 accumulator banks.
