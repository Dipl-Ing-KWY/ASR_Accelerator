# T5 M7 Panel Cache Edge Verification

Task ID: P4-003 / T5 focused verification  
Task Status: DONE for this directed M7 cache-edge scope  
Objective / Scope: Verify fixed FFN3 K=640 FILL/HIT panel data and cache lifecycle edges at the M7 feeder seam with a fake tile/M8 consumer. This is not the parent agent's 48-work M6 integration run.  
Owner Role: Independent verification  
Host / Simulator: Windows PowerShell, Icarus Verilog / `vvp`  
Requirement / Test IDs: Frozen T5 contract §§3–5; focused portions of T-DATA-01/03, T-CONTRACT-01, T-CTRL-01/02. This report does not close those broader test IDs.

## Bound Inputs and Snapshot

- Frozen contract: `reports/P4-003/20261129-throughput-t5-20261128T235649Z/contract.md`, v1.0, §§2–6; SHA-256 `124AE005DC2791A7C742A93FEFDFE194149C719956CB99305CBE4918ADA3F193`.
- Requested integrated baseline: commit `718c65477f1d5e1896d61a6733ed1232a93ac182`.
- Execution HEAD at final run: `7df425973d135ca3949c7e2a9419fff73c3376b9`. The branch advanced during verification with a parent-side evidence/TB commit. The tested product RTL blobs are unchanged from requested baseline `718c654` (verified with `git diff --quiet 718c..HEAD --` on all three listed product files, exit 0).
- Exact source hashes, including the directed testbench, generated constants and frozen contract, are in [inputs.sha256](inputs.sha256).
- Generated package: `build/t5-product-final/generated/p1006_reference_constants.sv`; SHA-256 `995A50CCD9E7F138EB268B1E379738F4F3CB7D162CE4744FEC52448945323C4F`.
- No product RTL or integration files were modified. The only new source is the owned directed testbench [tb_t5_panel_cache_edges.sv](../../../../pl/tb/dataflow/tb_t5_panel_cache_edges.sv).

## Independent Oracle and Coverage

The testbench computes expected bytes directly from scalar formulas before observing DUT signals:

- A byte: `(row * 29 + absolute_k * 7 + 0x31) mod 256`.
- B byte: `(absolute_k * 11 + column * 13 + 0x55) mod 256`.

The AXIS packet generator independently packs these expected bytes into the frozen row-major A and K-major B packet layouts. At every accepted MAC vector it checks the monotonically ordered absolute K (`slice_id * 64 + mac_q`), tag, all 16 A row lanes and all 16 B column lanes. Four complete feeder work traces were observed: FILL/compute with an unretired pending key, a second FILL/compute followed by successful HIT/compute, and a third FILL/compute before the wrong-Za negative. Aggregate: 2,560 MAC vectors and 81,920 scalar byte-lane comparisons.

Executed edge results:

| Check | Result |
|---|---|
| Cold HIT rejected before any AXIS byte | PASS, checked twice (including after reset of committed key) |
| FILL remains pending after response; wrong-tag retirement cannot publish or release it | PASS |
| Idle ABORT-like invalidation clears pending ownership; subsequent HIT is cold | PASS |
| Matching retirement publishes FILL key | PASS |
| Actual FILL and HIT q/lane bytes, ordering, tile context and tags | PASS, 640 K each, all rows/columns |
| Wrong-Za HIT accepts only its 8-byte PARAM; no A/B write, panel read, tile request or MAC | PASS |
| Reset after a committed cache key invalidates it | PASS, next HIT rejected before AXIS |
| Product/integration edits | None |

The fixture directly drives the documented M6 retirement/invalidation seam and substitutes a simple ready/response engine. It does not verify M6 programming, integrated fault-code/AXIS output reporting, the OUT K=2432 cache extent, randomized stress, Vivado inference/timing, board behavior, or the full 48-work packet/output ledger. Those remain outside this focused run.

## Commands and Results

Working directory: `D:\Github_Project\ASR_Accelerator-throughput-20261128T235649Z-t5`.

```powershell
iverilog -g2012 -s tb_t5_panel_cache_edges -o build/tests/t5-m7-cache-edges/tb_t5_panel_cache_edges.vvp build/t5-product-final/generated/p1006_reference_constants.sv pl/rtl/dataflow/m7_a_panel_cache.sv pl/rtl/dataflow/operand_reader.sv pl/rtl/dataflow/m7_projection_feed_overlap.sv pl/tb/dataflow/tb_t5_panel_cache_edges.sv
vvp build/tests/t5-m7-cache-edges/tb_t5_panel_cache_edges.vvp
```

- Compile exit: 0.
- Simulation exit: 0.
- Icarus emitted its known `constant selects in always_* processes are not currently supported (all bits will be included)` informational warning for `operand_reader.sv:45`; the directed simulation completed with all checks passing.
- Full command record: [final-commands.log](final-commands.log).
- Raw compiler output: [final-compile.log](final-compile.log).
- Full simulation output: [final-sim.log](final-sim.log).
- Earlier harness bring-up attempts are retained as `compile.log`, `sim.log`, and `rerun1-*` / `rerun2-*`; the final logs above correspond to the final TB hash and are authoritative.
- Testbench SHA-256: `FB01A7D7781654D9DFB721C163CE5099C8D60727A4C1ACF9B0CF114CD3319DC7`.

## Acceptance State and Handoff

- Directed M7 cache lifecycle and byte-lane checks: PASS.
- Independent scalar reference comparisons: PASS.
- Integrated 48-work M6 T5 acceptance: NOT_RUN by this subtask; see the parent agent's run.
- Synthesis, physical timing, board and end-to-end acceptance: NOT_RUN here.
- Open defect found in this focused scope: none.
- Next handoff: parent agent to include this focused evidence alongside the integrated 48-work result. No product-code change is requested from this run.
