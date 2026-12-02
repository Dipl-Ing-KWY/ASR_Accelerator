# T3 focused independent verification — corrected RTL

Task ID: P4-003 / T3
Task Status: PASS (focused RTL checks only)
Run ID: 20261129-throughput-t3-20261128T235649Z / focused-fixed
Owner Role: independent verification

## Frozen snapshot and oracle

- RTL commit and source snapshot: `927a8d6c312ab011eb4299528fc6da2a899d98dc` (`Fix 16x16 overlap B bank write index`). The branch HEAD was the same before and after the run.
- Source under test: `pl/rtl/dataflow/m7_projection_feed_overlap.sv`; unchanged shared `operand_reader.sv`.
- Focused TB, independent constants and formulas: `pl/tb/dataflow/tb_focused_t3_16x16.sv`, `../focused-constants-16x16.sv`. The test checks expected A/B bytes at K-vector q=0 for all 16 lanes in each bank. It does not use RTL output to construct expected values.
- Behavioral basis: throughput optimization plan §8 at `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`; `07_DATAFLOW_BUFFER_IMPL.md` §§1–3; `07_DATAFLOW_BUFFER.md` M07-TM-003/004/005/006 and M07-ERR-001; `00_INTERFACE_CONTRACT.md`; `TEST_PLAN.md` §§7–8.
- The previous pre-fix FAIL remains preserved at `../focused-report.md` with its raw log and code snapshot hash.

## Acceptance status

| Check | Result | Evidence |
|---|---|---|
| Bank0 q=0 A/B byte alignment | PASS: all 16 A and 16 B lanes match the independent formula | `focused-simulation.log` |
| Bank1 q=0 A/B byte alignment | PASS: all 16 A and 16 B lanes match after authenticated release and bank reuse | `focused-simulation.log` |
| Both banks full; third slice waits | PASS: held third-slice input does not fire before response | `focused-simulation.log` |
| Authenticated response release | PASS: released bank accepts the held input on the following edge | `focused-simulation.log` |
| Malformed response with valid RX beat | PASS: no A/B RAM write and no completion on the error edge; fault is recorded | `focused-simulation.log` |
| Cancel with synchronous RAM read outstanding | PASS: read drains to quiescent; coordinated reset then accepts and checks fresh work | `focused-simulation.log` |
| Full frozen 48-work replay | NOT_RUN here; root-owned replay | N/A |
| 8x8 bounded regression | NOT_RUN here | N/A |
| Synthesis, mapped RAM, route, board, and performance | NOT_RUN; outside this focused RTL simulation | N/A |

## Commands and environment

Host: Windows PowerShell; Icarus Verilog 12.0. Compiler output is preserved in `focused-compile.log`; the known Icarus constant-select notice from `operand_reader.sv` is non-fatal.

Compile (exit 0):

```powershell
iverilog -g2012 -s tb_focused_t3_16x16 -o build\t3-focused-fixed\focused-t3.vvp reports\P4-003\20261129-throughput-t3-20261128T235649Z\focused-constants-16x16.sv pl\rtl\dataflow\operand_reader.sv pl\rtl\dataflow\m7_projection_feed_overlap.sv pl\tb\dataflow\tb_focused_t3_16x16.sv
```

Simulation (exit 0):

```powershell
vvp build\t3-focused-fixed\focused-t3.vvp
```

The generated simulator image is in `build/t3-focused-fixed/`; compiler, simulator and version logs are in this report directory. No random seed, wall-clock sleep, board, or RTL edit was used.

## SHA-256 bindings

| File | SHA-256 |
|---|---|
| `pl/rtl/dataflow/m7_projection_feed_overlap.sv` | `E76DDC2E06797AAEBC209029ACE121E3310A0AE7C56C886A4036A1A0CE848725` |
| `pl/rtl/dataflow/operand_reader.sv` | `FBE1109A2E6EF95576456F49118DC0E5CD381538629D1F59EDC5E53D950E571F` |
| `pl/tb/dataflow/tb_focused_t3_16x16.sv` | `59D4AF9479F9E56DCAF5A6FD469F6ADDD5F1837D66F0030E101B7F3BB21173AE` |
| `../focused-constants-16x16.sv` | `9488DB0CBA749A3E71024C533EE8B7E369F568C48C5A1A8C6CB844365862DD5E` |
| `focused-compile.log` | `D1B39F833B09BF14AEAB0E3D3D6B4AEDCE343441CA1B4A47B7214D5BEC87BAAB` |
| `focused-simulation.log` | `F3BD9E6679D23370F9BEE0EA4A741C397552E1E51CC59778323E3ED997730532` |
| `iverilog-version.log` | `AFE39246EBEA2FC44B4DE97450548F6E0B4281F87666EFC2D35D2CF11968B282` |
| `build/t3-focused-fixed/focused-t3.vvp` | `018CB4A42146DC5B445A146C69C3771AEFA8139FF92E19D3066041B35484460B` |

## Limits and handoff

The fix passes the targeted bank1 byte and recovery checks. This result does not replace the root-owned 48-work Golden replay or the separate 8x8 regression, nor does it establish synthesis mapping, timing, board behavior, or throughput improvement.
