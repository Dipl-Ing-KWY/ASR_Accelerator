# T2 Independent Verification Report

- Task: P4-001 throughput T2; verifier scope: independent W4 narrow accumulator functional evidence only.
- Verification status: functional directed checks PASS on the frozen functional snapshot; T2 overall remains pending the separate SYNTH/ROUTE comparison owned by the main agent.
- Code snapshot: `540a3ab2faab09cbb803d2655d2981ec618910dc` (requested T2 functional snapshot). No RTL was modified by this verification task.
- Frozen plan: `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`, `docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md` §7 and §14; plan blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`.
- M8 contract: `docs/spec/implementation/08_COMPUTE_ENGINE_IMPL.md`, M8.S04 and verification/acceptance sections; behavior cross-checked against `docs/spec/08_COMPUTE_ENGINE.md` M08-NUM-002/003/006 and M08-FR-001.
- Implementation source SHA-256: `compute_engine_top.sv` 701D974CDF840930F31EB4CF0948B44305230F8F4552CB001833A0758CF5388D; `m8_w4_broadcast_array.sv` F847B4321ACCFBCBEEE7107BAC0B3FB00C16976FEA546C0C9D6157371D5938D9.
- Verification source SHA-256: `tb_t2_w4_narrow_independent.sv` 13F253C9EE2B6E4142071BECFA0FBBD625CABC0F815BB19A9E114385886748DB; `tb_t2_w4_fallback_elab.sv` 81DC1122D858AEB658BE0508E1029C2C2FA31B72886C234C17DC01C7AFCD42F1; `int64_oracle.py` 9B025F6478CB325D26FF327138938F6E589BC1DD1CEBECB4AC2C39C5102BB8C3.

## Independent oracle and pass criteria

The oracle is a Python scalar integer model that imports no RTL outputs. It decodes signed/unsigned 8-bit A and Za explicitly, signed W4 B explicitly, and accumulates every valid K prefix using Python arbitrary-precision integers with an explicit signed INT64 range check. It first checks the full contribution range [-2040, 2040] and every constant-product prefix length K=0..4096 against signed 24-bit limits. Directed sequences check both ±8,355,840 endpoints, a positive-to-negative sign crossing, 1x3 masking, and a fresh work with independently zeroed reference state. The oracle passed before DUT result comparisons; see `raw/int64_oracle.py` and `.log`.

RTL pass criteria: exact equality with the scalar 64-bit expected outputs; 24-bit prefix bounds; all four implementations have identical legal response identity/coordinates; each slice has 64 accepted and committed vectors; `mac_ready` stays asserted for every offered vector (II=1); legal row-major output and last flags; K=4097 descriptor faults and drains without output; cancellation emits no old result/response; a reset followed by a fresh work matches a zero-based oracle.

## Executions and evidence

| Check | Result | Command / evidence |
|---|---|---|
| Independent INT64 scalar prefix oracle | PASS, exit 0 | `python reports/P4-001/20261129-throughput-t2-20261128T235649Z-t2verify/raw/int64_oracle.py`; `raw/int64_oracle.log` |
| Directed W4 RTL functional test, Icarus | PASS, compile/run exit 0; 78,336 output checks | `iverilog -g2012 -s tb_t2_w4_narrow_independent -o build/t2_w4_independent.vvp pl/rtl/compute/m8_w4_broadcast_array.sv pl/rtl/compute/systolic_array.sv pl/rtl/compute/compute_engine_top.sv pl/tb/compute/tb_t2_w4_narrow_independent.sv`; `vvp build/t2_w4_independent.vvp`; `raw/icarus-functional.log` |
| Directed W4 RTL functional test, XSim | PASS, xvlog/xelab/xsim exit 0; 78,336 output checks | Source commands, initial tool-option/time-unit failures, retry commands, stderr, and final result are all retained in `raw/xsim-functional.log`; successful elaboration used `xelab work_t2.tb_t2_w4_narrow_independent -s t2_narrow_sim --debug typical --timescale 1ns/1ps --override_timeunit --override_timeprecision`, followed by `xsim t2_narrow_sim -runall` |
| Fallback parameter elaboration | PASS, compile/run exit 0 | Default 32-bit path; narrow requested with `MAX_TOTAL_K=4097, ACC_WIDTH=32`; narrow requested with `MAX_TOTAL_K=4096, ACC_WIDTH=40`; legal narrow `MAX_TOTAL_K=4096, ACC_WIDTH=32`. Command/evidence: `raw/fallback-elaboration.log` |
| T0a real W4 replay | PASS on source commit `540a3ab2faab09cbb803d2655d2981ec618910dc`, both narrow flags and steady/stressed modes; each run retires four works | `reports/P4-001/20261129-throughput-t2-20261128T235649Z/raw/replay-{0,1}/execution.json`, `steady.log`, `stressed.log`; XSim 2025.2. Vector SHA-256 `AA8AEFEBADAF343AB35D11008E5625F5754486EAE89A40645B29AE0DBF566071`; all compile/elaborate/run exits 0 |
| Physical 24/32 resource/feedback path comparison | NOT_RUN by this verifier | Main agent owns this comparison; companion run artifacts are `reports/P4-001/20261129-throughput-t2-20261128T235649Z/raw/synth-{0,1}/` and `route-{0,1}/`; conclusions stay with the main task report |

The directed RTL matrix instantiates 2x4 DSP rows and 2x4 LUT rows, each at external 32-bit width with narrow storage disabled/enabled. It uses 64-K slices through K=4096, signed-A nonzero-Za positive extreme, unsigned-A negative extreme, sign flip, odd 1x3 geometry with disabled row/column, a completed work immediately followed by a different work, and partial work cancellation followed by reset and a fresh work. D3 precheck rejects a K=4097 descriptor.

## Gate state

- Oracle and directed functional subset: PASS.
- T-COMPUTE-01 arithmetic subset for this W4 accumulator change: PASS; this does not sign off all profiles or the entire P4-002 suite.
- T-COMPUTE-02 cancellation/reset functional subset: PASS; synthesis/route timing and resource criteria remain NOT_RUN here.
- HOST: N/A. BOARD: NOT_RUN. PERF: NOT_RUN. SYNTH/ROUTE: NOT_RUN by verifier, pending main-agent comparison.
