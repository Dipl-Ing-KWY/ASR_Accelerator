# T3 focused independent verification

Task ID: P4-003 / T3
Task Status: FAIL (focused RTL check; defect isolated for implementation owner)
Run ID: 20261129-throughput-t3-20261128T235649Z / focused-run
Owner Role: independent verification

## Frozen inputs and snapshot

- Plan: `docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md` §8 from `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`.
- Behavioral dependencies: `docs/spec/implementation/07_DATAFLOW_BUFFER_IMPL.md` §§1–3, `docs/spec/07_DATAFLOW_BUFFER.md` (M07-TM-003/004/005/006 and M07-ERR-001), `docs/spec/00_INTERFACE_CONTRACT.md`, and `docs/verification/TEST_PLAN.md` §§7–8.
- RTL under test: overlap feeder commit `fe56509b3defa2ec6b21639181c9ee5327f6b251`; current branch HEAD at execution: `53fb0162ce5a071f9a3af332a8a9e984355eab07`. Top-level parameter pass-through was not exercised by this leaf test.
- Independent setup: 16x16/K64 constants stub `focused-constants-16x16.sv`; direct feeder parameters M_ROWS=16 and N_COLS=16. Expected packet bytes and vectors are calculated from the TB's formulas, independent of RTL RAM contents and outputs.
- Scope excludes full frozen 48-work replay, complete M7/M8 results, synthesis/physical RAM mapping, route, board, and performance acceptance.

## Criteria and results

| Check | Expected result | Status | Evidence |
|---|---|---|---|
| First slice q=0 physical vectors | Each of 16 A rows and 16 B columns equals independent byte formula | PASS | `focused-run/focused-simulation.log` |
| Bank1 slice q=0 B vector | Each B column contains its independently packed input byte | FAIL | All 16 B lanes are `X`; expected values range `05,10,...,aa` in `focused-run/focused-simulation.log` |
| Both banks full | Third-slice A beat remains held before response; wrong/no response does not release capacity | PASS | `focused-run/focused-simulation.log` |
| Authenticated release edge | Response edge releases bank; held input writes on the following edge only | PASS | `focused-run/focused-simulation.log` |
| Bad response + valid input same edge | No A/B write and no completion; fault is recorded | PASS | `focused-run/focused-simulation.log` |
| Cancel with RAM read outstanding | Outstanding read drains to quiescent; coordinated reset allows fresh retry | PASS | `focused-run/focused-simulation.log` |
| Full 48-work Golden/replay | Complete work outputs and A/B comparison | NOT_RUN | Root-owned replay |
| 8x8 regression | Existing bounded protocol regression | NOT_RUN | Not run in this focused task |
| Synthesis/route/board/performance | Physical storage mapping, timing and deployment claims | NOT_RUN | Outside focused simulation |

The B-only failure on bank1 is consistent with an out-of-range bank-bit concatenation in the current RAM write address. This is a diagnosis from independent expected bytes and observed X values; implementation owner must verify/fix the RTL. No RTL was changed here.

## Commands and environment

Host: Windows PowerShell; Icarus Verilog at `D:\iverilog\bin\iverilog.exe` (compile emitted the known `constant selects in always_* processes are not currently supported` warning from `operand_reader.sv`).

Compile command (exit 0):

```powershell
iverilog -g2012 -s tb_focused_t3_16x16 -o reports\P4-003\20261129-throughput-t3-20261128T235649Z\focused-run\focused-t3.vvp reports\P4-003\20261129-throughput-t3-20261128T235649Z\focused-constants-16x16.sv pl\rtl\dataflow\operand_reader.sv pl\rtl\dataflow\m7_projection_feed_overlap.sv pl\tb\dataflow\tb_focused_t3_16x16.sv
```

Simulation command (exit 1; intentional fatal on the bank1 mismatch):

```powershell
vvp reports\P4-003\20261129-throughput-t3-20261128T235649Z\focused-run\focused-t3.vvp
```

Full compiler output: `focused-run/focused-compile.log`. Full raw simulation output: `focused-run/focused-simulation.log`. The run is deterministic; no random seed or wall-clock ordering is used.

## Hashes

SHA-256 values bind the actual leaf RTL, test and raw evidence used for this run:

| File | SHA-256 |
|---|---|
| `pl/rtl/dataflow/m7_projection_feed_overlap.sv` | `D159A43E072CE8B5FF6DD73193C0BE5EB665BC202566AC204EA29E3ED5018DD9` |
| `pl/rtl/dataflow/operand_reader.sv` | `FBE1109A2E6EF95576456F49118DC0E5CD381538629D1F59EDC5E53D950E571F` |
| `pl/tb/dataflow/tb_focused_t3_16x16.sv` | `59D4AF9479F9E56DCAF5A6FD469F6ADDD5F1837D66F0030E101B7F3BB21173AE` |
| `focused-constants-16x16.sv` | `9488DB0CBA749A3E71024C533EE8B7E369F568C48C5A1A8C6CB844365862DD5E` |
| `focused-run/focused-compile.log` | `D1B39F833B09BF14AEAB0E3D3D6B4AEDCE343441CA1B4A47B7214D5BEC87BAAB` |
| `focused-run/focused-simulation.log` | `6F763DBEE82D380911AEECAD80401B636C7F3A27173B147D34FC4D16AF21C7D4` |

## Handoff

Implementation owner: inspect bank1 B write page addressing in `m7_overlap_tile_ram`; retain this failing test as a regression. After RTL repair, re-run this test and the root-owned 48-work full replay. No board or synthesis resources were used.
