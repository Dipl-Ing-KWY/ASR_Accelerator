# P4-001 W4 clock pipeline independent verification

Task sub-ID: `20261128-m8-clock160-pipeline-verify`  
Status: **PASS for the focused host RTL scope**  
Run date: 2026-11-28  
Host: Windows / PowerShell; Icarus Verilog 12.0 (devel), `vvp`  
Source HEAD at freeze: `caa2be75ad100b649bf1adc4e7013982e204c8c3`  
Frozen implementation identity: SHA-256 values in [snapshot_hashes.json](snapshot_hashes.json). The RTL files match the three identities in the task package's `inputs.json`. The run compiled copied source under `rtl/`, not the mutable worktree sources.

## Frozen requirements and independent criterion

Read `M8_W4A8_BROADCAST_CANDIDATE.md` and `M8_SYSTOLIC_PROTOTYPE.md` before RTL review. The candidate requires the old W4 commit offset `D=2` to remain, and sets the extra contribution pipeline offset to `D=3`. A tile request accepted at edge E must make its first legal MAC available for acceptance at E+1; subsequent MACs may be accepted each cycle. Each accepted MAC commits at its specified edge `E_mac + D`. First slice clears sums, a later slice preserves them. Flush/cancel on a due edge must discard the old in-flight contribution and pending commit/output.

The [independent integer oracle](oracle.md) computes each output directly from the hand-selected signed inputs. It checks all nine final outputs, including the paired DSP columns, odd scalar tail, and LUT rows.

## Acceptance results

| Check | Status | Evidence |
|---|---|---|
| W4 `D=2` retained, single-lane mode | PASS | `run-mode1_d2.log` |
| W4 `D=3`, extra contribution register, single-lane mode | PASS | `run-mode1_d3.log` |
| W4 `D=2`, DSP-pair mode | PASS | `run-mode2_d2.log` |
| W4 `D=3`, DSP-pair mode | PASS | `run-mode2_d3.log` |
| First MAC ready/accepted at E+1; two subsequent MACs accepted one per cycle | PASS | All four mode logs; assertions in [testbench](../../../../../pl/tb/compute/tb_m8_w4_clock_pipeline.sv) |
| Paired columns, odd scalar tail, LUT rows, final row-major sums across slices | PASS | All four mode logs; exact matrix in [oracle](oracle.md) |
| Cancel exactly when a single-MAC final result would commit: no commit/output/response; clean restart | PASS | All four mode logs |
| Illegal MAC on an older valid contribution's due edge: no commit/output/response; reset and clean restart | PASS | All four mode logs |
| Full 16×32 real-work replay, default W8 regression, pair-exhaustive regression | NOT RUN by this focused subtask; returned to main Agent | To be recorded with its full-work evidence |
| Synthesis, route, board, end-to-end | NOT RUN | Out of scope for this subtask; no heavy implementation run was started |

The TB's edge counter uses a nonblocking increment; the accepted MAC cycle is sampled after NBA while the ready/valid handshake is checked at the sampling edge. This avoids an active-region race between the counter and the driver.

## Commands and artifacts

Executed from `D:\Github_Project\ASR_Accelerator`; build working directory was `build/tests/20261128-m8-clock160-pipeline-verify`.

For each `case` in `mode1_d2`, `mode1_d3`, `mode2_d2`, `mode2_d3`:

```powershell
iverilog -g2012 -s tb_m8_w4_clock_pipeline_$case -o $case.vvp rtl/compute_engine_top.sv rtl/m8_w4_broadcast_array.sv rtl/systolic_array.sv rtl/tb_m8_w4_clock_pipeline.sv
vvp $case.vvp
```

All eight commands returned exit code 0. Exact compile command/exit records are in `evidence/compile/`; complete simulator output is in the four `run-*.log` files. The four compiled `.vvp` executables and all frozen RTL/spec inputs are retained in this directory. Tool version is in `iverilog-version.txt`; source HEAD is in `source-head.txt`.

## Handoff

Focused verification passed. This does not establish the full 16×32 work replay, default W8 regression, pair-exhaustive run, implementation timing, board behavior, or deployability. Main Agent owns those requested follow-up runs and should combine this evidence with their results.

