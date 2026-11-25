# M7.S05/S06 accepted-source regression

**Status: PASS.** This is a directed rerun of the leaf test against the final live S05/S06 sources supplied for acceptance, with one added regression for continuous result traffic.

## Directed regression added

`continuous_valid_pending_commit_payload_toggle` keeps `result_valid` asserted over three adjacent transfers for a 1×3 work. After the first transfer leaves a write pending, the test changes the tag/coordinates/value/last payload to the second legal result and asserts `result_ready` remains high. At that next edge, the first write must commit while the second result is accepted. The test then changes the payload again for the third result, checks the received-versus-committed boundary, and sends the stored words through the independent packing scoreboard to verify all values and byte framing.

## Snapshot and execution

This workspace has no Git metadata. The executed copies and frozen spec/oracle files are in [snapshot/](snapshot/) and hashed by [snapshot/sha256.txt](snapshot/sha256.txt). The live implementation and testbench matched the snapshot after simulation; full comparison is in [raw/post-run-source-identity.txt](raw/post-run-source-identity.txt).

| File | SHA-256 |
|---|---|
| `result_store.sv` | `AEBF286D510C6600552C5CB7B6B7BE6C7891B208A0A3BAEE31BF9B25E7737FEC` |
| `axis_tx_packer.sv` | `CDCCFCD2E398C6BFE07E0FBCB90551BC268FC592C9A34C00082499EB688213B8` |
| `tb_m7_result_tx.sv` | `B555B556E0E23311F61C4EB67AF3910098E292BA91A1EEE232481A09FBBCA0C3` |

Command, working directory, and exit codes are recorded in [raw/commands.txt](raw/commands.txt). Icarus Verilog 12.0 development build compiled with exit code `0`; simulation exited `0`. Full compile and simulation logs are in [raw/compile.log](raw/compile.log) and [raw/simulation.log](raw/simulation.log).

## Outcome

- Existing six shapes pass, including 1×1, odd/even totals, partial dimensions, and 8×8.
- The new continuous-valid/payload-toggle pending-write regression passes.
- Five malformed result checks pass; all S05 commit/read and S06 pack/keep/last/byte-count checks pass.
- Pending-write and pending-read cancellation pass. Stalled-beat cancellation passes with `TREADY` low, and with `TREADY` asserted on the cancel edge.
- Final simulation reports `188` checks, `7` transactions, `18` AXIS stall cycles, `5` malformed cases, and `4` cancel cases.

This remains a leaf simulation. M7 work-controller final-slice gating and M7/M8 integration replay are outside this result.
