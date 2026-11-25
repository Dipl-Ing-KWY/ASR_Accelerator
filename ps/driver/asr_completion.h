/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_COMPLETION_H
#define ASR_COMPLETION_H

/* Caller owns the object and serializes every operation with its job lock.
 * This portable reducer does not schedule, perform I/O, copy, or manage pins.
 */
#ifdef __KERNEL__
#include <linux/types.h>
typedef u64 asr_completion_u64;
typedef u32 asr_completion_u32;
#else
#include <stdint.h>
typedef uint64_t asr_completion_u64;
typedef uint32_t asr_completion_u32;
#endif

enum asr_completion_rc {
  ASR_COMPLETION_RC_OK = 0,
  ASR_COMPLETION_RC_INVALID = 1,
  ASR_COMPLETION_RC_STALE = 2,
  ASR_COMPLETION_RC_DUPLICATE = 3,
  ASR_COMPLETION_RC_CONFLICT = 4,
  ASR_COMPLETION_RC_BUSY = 5,
  ASR_COMPLETION_RC_WAIT_EXPIRED = 6,
  ASR_COMPLETION_RC_TERMINAL = 7
};
enum asr_completion_phase {
  ASR_COMPLETION_PHASE_READY = 0,
  ASR_COMPLETION_PHASE_ACTIVE = 1,
  ASR_COMPLETION_PHASE_COPYING = 2,
  ASR_COMPLETION_PHASE_COPIED = 3,
  ASR_COMPLETION_PHASE_BETWEEN = 4,
  ASR_COMPLETION_PHASE_PUBLISH_READY = 5,
  ASR_COMPLETION_PHASE_RECOVERING = 6,
  ASR_COMPLETION_PHASE_FINISHED = 7
};
enum asr_completion_result {
  ASR_COMPLETION_RESULT_PENDING = 0,
  ASR_COMPLETION_RESULT_SUCCESS = 1,
  ASR_COMPLETION_RESULT_ERROR = 2,
  ASR_COMPLETION_RESULT_CANCELLED = 3,
  ASR_COMPLETION_RESULT_TIMEOUT = 4,
  ASR_COMPLETION_RESULT_OFFLINE = 5
};
enum asr_completion_source {
  ASR_COMPLETION_SOURCE_TX = 1,
  ASR_COMPLETION_SOURCE_RX = 2,
  ASR_COMPLETION_SOURCE_PL = 3
};
enum asr_completion_event_outcome {
  ASR_COMPLETION_EVENT_OK = 0,
  ASR_COMPLETION_EVENT_ERROR = 1,
  ASR_COMPLETION_EVENT_ABORTED = 2
};
enum asr_completion_copy_outcome {
  ASR_COMPLETION_COPY_OK = 0,
  ASR_COMPLETION_COPY_FAILED = 1,
  ASR_COMPLETION_COPY_SKIPPED = 2
};
enum asr_completion_proof {
  ASR_COMPLETION_PROOF_TX_QUIET = 1,
  ASR_COMPLETION_PROOF_RX_QUIET = 2,
  ASR_COMPLETION_PROOF_STREAM_ISOLATED = 4,
  ASR_COMPLETION_PROOF_LOCAL_CLEAR = 8,
  ASR_COMPLETION_PROOF_CALLBACKS_DRAINED = 16,
  ASR_COMPLETION_PROOF_EXECUTOR_QUIET = 32,
  ASR_COMPLETION_PROOF_ALL = 63
};
enum asr_completion_reason {
  ASR_COMPLETION_REASON_NONE = 0,
  ASR_COMPLETION_REASON_DMA = 1,
  ASR_COMPLETION_REASON_PL = 2,
  ASR_COMPLETION_REASON_LENGTH = 3,
  ASR_COMPLETION_REASON_CONFLICT = 4,
  ASR_COMPLETION_REASON_COPY = 5,
  ASR_COMPLETION_REASON_EXECUTOR = 6,
  ASR_COMPLETION_REASON_TIME_OVERFLOW = 7,
  ASR_COMPLETION_REASON_PROTOCOL = 8,
  ASR_COMPLETION_REASON_CANCEL = 9,
  ASR_COMPLETION_REASON_CLOSE = 10,
  ASR_COMPLETION_REASON_DEADLINE = 11,
  ASR_COMPLETION_REASON_STOP_TIMEOUT = 12
};
#define ASR_COMPLETION_COUNT_IN 1u
#define ASR_COMPLETION_COUNT_OUT 2u
#define ASR_COMPLETION_MASK_TX 1u
#define ASR_COMPLETION_MASK_RX 2u
#define ASR_COMPLETION_MASK_PL 4u
struct asr_completion_job_id {
  asr_completion_u64 epoch, job_seq;
};
struct asr_completion_work_id {
  struct asr_completion_job_id job;
  asr_completion_u32 work_seq, host_tag;
};
struct asr_completion_cfg {
  struct asr_completion_job_id id;
  asr_completion_u32 work_count;
  asr_completion_u64 job_budget_ns, recovery_budget_ns;
};
struct asr_completion_work {
  struct asr_completion_work_id id;
  asr_completion_u64 expect_in_bytes, expect_out_bytes, work_budget_ns;
};
struct asr_completion_event {
  struct asr_completion_work_id id;
  asr_completion_u32 source, outcome;
  asr_completion_u64 cookie, in_bytes, out_bytes;
  asr_completion_u32 count_valid, reason, raw_status;
};
struct asr_completion_view {
  struct asr_completion_job_id id;
  asr_completion_u32 phase, result, reason, first_error_reason, first_error_raw;
  asr_completion_u32 first_error_source, first_recovery_trigger;
  asr_completion_u32 work_count, completed_works, current_work_seq,
      received_mask;
  asr_completion_u32 cookie_bound_mask, publication_count;
  asr_completion_u64 job_deadline_ns, work_deadline_ns, recovery_deadline_ns,
      next_deadline_ns;
  asr_completion_u32 owner_closed, cancel_requested, copy_inflight,
      output_valid;
  asr_completion_u32 output_consumable, buffers_reusable, release_allowed,
      device_offline;
  asr_completion_u64 stale_events, duplicate_events, conflicting_events,
      late_events;
};
struct asr_completion_state {
  struct asr_completion_view view;
  struct asr_completion_work work;
  struct asr_completion_event events[3];
  asr_completion_u64 cookies[2], last_now_ns, recovery_budget_ns;
  asr_completion_u32 proof_bits, has_work, initialized, event_seen_mask,
      work_retired;
};

enum asr_completion_rc asr_completion_init(struct asr_completion_state *,
                                           const struct asr_completion_cfg *,
                                           asr_completion_u64 now_ns);
enum asr_completion_rc
asr_completion_begin_work(struct asr_completion_state *,
                          const struct asr_completion_work *,
                          asr_completion_u64 now_ns);
enum asr_completion_rc
asr_completion_bind_cookie(struct asr_completion_state *,
                           const struct asr_completion_work_id *,
                           asr_completion_u32 source, asr_completion_u64 cookie,
                           asr_completion_u64 now_ns);
enum asr_completion_rc asr_completion_event(struct asr_completion_state *,
                                            const struct asr_completion_event *,
                                            asr_completion_u64 now_ns);
enum asr_completion_rc
asr_completion_cancel(struct asr_completion_state *,
                      const struct asr_completion_job_id *,
                      asr_completion_u64 now_ns);
enum asr_completion_rc
asr_completion_close(struct asr_completion_state *,
                     const struct asr_completion_job_id *,
                     asr_completion_u64 now_ns);
enum asr_completion_rc asr_completion_fail(struct asr_completion_state *,
                                           const struct asr_completion_job_id *,
                                           asr_completion_u32 reason,
                                           asr_completion_u32 raw,
                                           asr_completion_u64 now_ns);
enum asr_completion_rc asr_completion_tick(struct asr_completion_state *,
                                           asr_completion_u64 now_ns);
enum asr_completion_rc
asr_completion_claim_copy(struct asr_completion_state *,
                          const struct asr_completion_work_id *,
                          asr_completion_u64 now_ns);
enum asr_completion_rc
asr_completion_copy_done(struct asr_completion_state *,
                         const struct asr_completion_work_id *,
                         asr_completion_u32 outcome, asr_completion_u64 now_ns);
enum asr_completion_rc asr_completion_retire_work(
    struct asr_completion_state *, const struct asr_completion_work_id *,
    asr_completion_u32 proof_bits, asr_completion_u64 now_ns);
enum asr_completion_rc
asr_completion_publish_success(struct asr_completion_state *,
                               const struct asr_completion_job_id *,
                               asr_completion_u64 now_ns);
enum asr_completion_rc asr_completion_stop_proof(
    struct asr_completion_state *, const struct asr_completion_job_id *,
    asr_completion_u32 proof_bits, asr_completion_u64 now_ns);
void asr_completion_observe(const struct asr_completion_state *,
                            struct asr_completion_view *);
enum asr_completion_rc asr_completion_wait(struct asr_completion_state *,
                                           const struct asr_completion_job_id *,
                                           asr_completion_u64 now_ns,
                                           asr_completion_u64 wait_deadline_ns,
                                           struct asr_completion_view *);

#endif
