# P6-002 PS executor handoff: full-projection PL replay

The separate full-projection diagnostic passed on the Navigator for both OUT and FFN3. The runtime executor and ORT integration below remain open. [Board evidence](summary.md)

The diagnostic module `asr_projection_full_replay.ko` accepts `projection=out|ffn3`. Kbuild used the pinned `6.12.40-xilinx-g31626ef92ff1` ARM32 kernel, `ARCH=arm`, and `W=1`. [Build hashes and generated stream manifest](../../../build/board/p4_005_projection_20261125/full-replay-module/) · [Build bundle](../../../build/board/p4_005_projection_20261125/full-projection-replay-offline-candidate.zip)

## Decision

The P4-005 Navigator bitstream and generated M6 table support each complete 96-work projection as a **software-orchestrated sequence of 96 independent M6 work transactions**. They do not support a single M6 START that runs an entire projection: M6 validates and schedules one `(block, shape, work)` per START, and M7/M8 returns one 8×8 tile per transaction. The PS can reuse the existing per-work RX-arm → START → MM2S → TX/RX/M6 completion sequence and assemble tiles only after each work has completed and its DMA channels are synchronized.

The existing P4-005 replay module cannot perform this sequence under its frozen fixture contract. Keep that fixture unchanged. The implementable next slice is a separate **full-projection replay diagnostic** using the same immutable P1-006 work stream and a new generator/schema. It can prove real PL arithmetic for one complete projection after board validation. It does not supply M5 submit/wait, `/dev/asr-staging`, ORT, worker cancellation, or a production HYBRID path.

## Frozen evidence and capacity

The configured Navigator control profile has `MAX_IN_PACKET_BYTES=0x9808` (38,920 B) and `MAX_OUT_PACKET_BYTES=0x100` (256 B). Its generated work table has OUT work IDs 0–95 and FFN3 work IDs 0–95. Each has output size 256 B; OUT inputs are 38,920 B each and FFN3 inputs are 10,248 B each. `lookup_work()` validates these individual descriptors; `lookup_projection()` provides their M/N origins and valid extents. `navigator_projection_core` forwards a single accepted M6 descriptor into `m7_projection_work` and waits for that work's response before M6 can reach DONE.

P1-006 has matching full-stream data and identity in `model/prepared/20261123-navigator-8x8-reference/manifest.json`:

| Projection | Work count | TX stream / SHA-256 | Work-output stream / SHA-256 | Logical INT32 aggregate |
|---|---:|---|---|---:|
| OUT | 96 | 3,741,696 B / `7faca77e7cb3ae8b83b173efa925e85d5a375dbe58f5931505dff2a9e9763d4a` | 24,576 B / `74ffbe2058793f58a94945067f27293c6e947b313875cc80114b9fb924e4728` | 24,576 B |
| FFN3 | 96 | 989,184 B / `bb4d35d5457fd759fd5bc67f1f30eabadf8876d20dc5d3c5b684157b5b42ee7f` | 24,576 B / `9a96ab8a4236ac3002c2a1d634aa04033c87155fb4f93a23c6539ca2a31a10a8` | 24,576 B |

The exact bundle manifest SHA-256 is `ad58e50dc22b4897a67967891cf25d81377b791c6397ebb6269431a634c075fd`; P1-006 board hardware validation is `NOT_RUN`. The generated M6 parameter package reports `BUILD_ID=f6000004`, `CONFIG_ID=f6000304`. These facts establish matching offline inputs, per-work capacity, and a full lookup table, not loaded-bitstream identity or board correctness.

The current P4-005 image from `generate_projection_replay_vectors.py` is only 49,680 B and contains OUT work 0 TX+Golden and FFN3 work 0 TX+Golden. The current driver caps each completion check at a 256 B result and hardcodes OUT0/FFN3_0, one missing-TX abort, and FFN3_0 retry. It checks one tile against Golden and never assembles a full aggregate. It is intentionally not a full-projection executor.

## Proposed scoped implementation

Use a new diagnostic build mode/artifact rather than changing the old fixture's meaning. It may share reviewed low-level M5 routines, but it must not route through `ASR_STAGING_SUBMIT_FIXED`: that UAPI only pins a fixed submission snapshot and returns a staging token, not a DMA execution result.

1. **Independent full-vector generator**: add a sibling to `scripts/model_preparation/generate_projection_replay_vectors.py`. First run the existing P1-006 validator; then require the expected OUT/FFN3 block and schedule identities and exactly 96 contiguous work IDs. Derive every TX slot offset/length and per-work Golden offset from each P1-006 `schedule.json`, verify file bounds and all declared source hashes, and emit a new firmware image plus metadata binding the bundle manifest, validation result, profile, both schedules, TX streams, Golden streams, generator and generated record table. Do not infer TX offsets from `work_id * input_bytes` unless the validated schedule proves that equality.
2. **Generated work records**: for each work emit `{block, shape, work_id, tx_offset, input_bytes, output_bytes, golden_offset, m0, n0, m_valid, n_valid}` from the validated schedule. Verify records match the P4-005 `control_profile.json` for all 192 entries. Keep source/layout identities in the artifact manifest and require the module to compare the loaded FPGA fixture/build/config identity before DMA use.
3. **One projection per diagnostic invocation**: select only OUT or FFN3. Walk work IDs 0 through 95 in schedule order. Reuse one TX DMA buffer sized for 38,920 B, one RX DMA buffer sized for a 256 B tile plus guards, and a separate ordinary kernel-memory aggregate of 24,576 B. Do not allocate the whole TX stream in coherent memory. For each record, set a unique nonzero tag within the run; configure exact descriptor lengths; arm RX before START; then issue TX. Accept success only after the matching epoch/tag TX and RX callbacks, matching M6 DONE/tag, exact counters and actual length, payload/guard checks, `dmaengine_synchronize()` for both channels, IRQ synchronization, and M6 W1C/idle checks.
4. **Tile assembly**: compare the returned 256 B tile with the corresponding P1-006 Golden bytes, then copy each valid row from its row-major tile position into the private aggregate using schedule coordinates and the canonical copy plan (the same row-copy semantics used by `PreparedJob::copy_row`). Validate all source/destination ranges before copying. Only after all 96 work IDs pass, compare the complete aggregate byte-for-byte with an independently generated full INT32 oracle. Publish a single success marker and aggregate SHA-256 only then; any error/timeout/cancel invalidates the entire logical output and publishes no partial aggregate.
5. **Failure and lifetime**: keep the existing proof order: stop/terminate M6, halt and prove both DMA directions stopped, synchronize callbacks and IRQ, then reset/release/free. If stop cannot be proven, quarantine and retain every resource the current probe retains. A failure in any work aborts the projection; no transparent retry, CPU fallback, or continuation from a later work. Define a whole-invocation deadline separately from the existing 2 s per-work deadline; P4-005's per-work timeout is not evidence for a 96-work job deadline. The diagnostic module must not expose arbitrary user work descriptors or userspace DMA addresses.

Likely code seams in the P4-005 probe are `projection_tx()` / `projection_golden()` (currently only block-based work-0 offsets), the two-entry `cases[]` in `joint_init()`, `run_work()` (single-work protocol and guards), and the current final success/stop path. Extract a work-level primitive with explicit validated record and tile destination before adding an outer whole-projection loop. Preserve the current P4-005 fixture build and runner as regression coverage; package the full replay with its own mode, firmware name, manifest, and acceptance label.

## Required independent verification before board use

- Generator positive case covers both full schedules; negative cases cover missing/duplicate/gapped work IDs, bad block/shape, modified schedule/source hash, truncated TX or Golden streams, incorrect descriptor lengths, invalid copy coordinates and wrong manifest/profile identity.
- Host replay-parser tests establish exact firmware offsets and all 192 descriptor/GOLD slices. An independent copy-plan oracle assembles the aggregate without calling the production HAL host backend or using PL results as expected data.
- RTL regression uses the complete 96-work OUT and FFN3 order, checks each descriptor against M6 tables, and compares every tile and the full aggregate. Preserve abort, bad packet, result backpressure, W1C restart and reset-recovery tests.
- Driver/static tests cover work order, unique tags, RX-before-START-before-TX order for every work, no reuse before callback/IRQ synchronization, fault at first/middle/last work, deadline expiry, invalid aggregate discard, and stop-unproven quarantine. Verify per-work and whole-invocation timing separately.
- Rebuild module against the pinned ARM32 target kernel, package hashes, and all pre-existing P4-005 tests before any live board use. Board evidence must bind actual loaded bitstream/firmware, M6 build/config readback, DMA provider identity, per-work traces, final aggregate hash and full execution duration. No board operation was performed for this handoff.

## Boundary to a true HYBRID backend

Even a passing full-projection replay diagnostic remains separate from M4/M5 production use. The next runtime work still needs the M5.S05 executor, M5.S06/S07 completion and recovery integration, a production-owned buffer/lease lifecycle, deadline/cancel-and-drain semantics, a real HAL `submit/wait/unpack` backend factory, and an ORT test proving all 96 work results assemble to the requested tensor before successful Compute return. `LinuxStagedJob::submit_fixed()` is staging-only; do not present its token as completion or bind the host backend under a HYBRID label.
