/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_AUDIO_PERIOD_H
#define ASR_AUDIO_PERIOD_H
#ifdef __KERNEL__
#include <linux/types.h>
typedef u32 asr_audio_period_u32;
typedef u64 asr_audio_period_u64;
#else
#include <stdint.h>
typedef uint32_t asr_audio_period_u32;
typedef uint64_t asr_audio_period_u64;
#endif

/* Private state. Caller owns storage and serializes all calls. */
enum asr_audio_period_rc {
  ASR_AUDIO_PERIOD_RC_OK = 0,
  ASR_AUDIO_PERIOD_RC_INVALID = 1,
  ASR_AUDIO_PERIOD_RC_STALE = 2,
  ASR_AUDIO_PERIOD_RC_DUPLICATE = 3,
  ASR_AUDIO_PERIOD_RC_CONFLICT = 4,
  ASR_AUDIO_PERIOD_RC_BUSY = 5,
  ASR_AUDIO_PERIOD_RC_EMPTY = 6,
  ASR_AUDIO_PERIOD_RC_EXHAUSTED = 7,
  ASR_AUDIO_PERIOD_RC_OFFLINE = 8,
  ASR_AUDIO_PERIOD_RC_CLOSED = 9
};
enum asr_audio_period_phase {
  ASR_AUDIO_PERIOD_PHASE_STOPPED = 0,
  ASR_AUDIO_PERIOD_PHASE_PREPARING = 1,
  ASR_AUDIO_PERIOD_PHASE_RUNNING = 2,
  ASR_AUDIO_PERIOD_PHASE_RECOVERING = 3,
  ASR_AUDIO_PERIOD_PHASE_OFFLINE = 4,
  ASR_AUDIO_PERIOD_PHASE_CLOSED = 5
};
enum asr_audio_period_slot_state {
  ASR_AUDIO_PERIOD_SLOT_AVAILABLE = 0,
  ASR_AUDIO_PERIOD_SLOT_QUEUED = 1,
  ASR_AUDIO_PERIOD_SLOT_DEVICE = 2,
  ASR_AUDIO_PERIOD_SLOT_COMPLETE = 3,
  ASR_AUDIO_PERIOD_SLOT_CPU_OWNED = 4
};
enum asr_audio_period_outcome {
  ASR_AUDIO_PERIOD_EVENT_OK = 0,
  ASR_AUDIO_PERIOD_EVENT_ERROR = 1,
  ASR_AUDIO_PERIOD_EVENT_ABORTED = 2
};
enum asr_audio_period_reason {
  ASR_AUDIO_PERIOD_REASON_NONE = 0,
  ASR_AUDIO_PERIOD_REASON_STOP = 1,
  ASR_AUDIO_PERIOD_REASON_CLOSE = 2,
  ASR_AUDIO_PERIOD_REASON_DMA = 3,
  ASR_AUDIO_PERIOD_REASON_LENGTH = 4,
  ASR_AUDIO_PERIOD_REASON_OVERFLOW = 5,
  ASR_AUDIO_PERIOD_REASON_FRAME = 6,
  ASR_AUDIO_PERIOD_REASON_CLOCK = 7,
  ASR_AUDIO_PERIOD_REASON_PROTOCOL = 8,
  ASR_AUDIO_PERIOD_REASON_CONFLICT = 9,
  ASR_AUDIO_PERIOD_REASON_COUNTER = 10,
  ASR_AUDIO_PERIOD_REASON_STOP_TIMEOUT = 11
};
enum asr_audio_period_proof {
  ASR_AUDIO_PERIOD_PROOF_DMA_QUIET = 1,
  ASR_AUDIO_PERIOD_PROOF_SOURCE_QUIET = 2,
  ASR_AUDIO_PERIOD_PROOF_STREAM_CLEAR = 4,
  ASR_AUDIO_PERIOD_PROOF_CALLBACKS_DRAINED = 8,
  ASR_AUDIO_PERIOD_PROOF_EXECUTOR_QUIET = 16,
  ASR_AUDIO_PERIOD_PROOF_ALL = 31
};
enum asr_audio_period_ready {
  ASR_AUDIO_PERIOD_READY_DMA_ARMED = 1,
  ASR_AUDIO_PERIOD_READY_SOURCE_CONFIGURED = 2,
  ASR_AUDIO_PERIOD_READY_CONSUMER_READY = 4,
  ASR_AUDIO_PERIOD_READY_ALL = 7
};
struct asr_audio_period_cfg {
  asr_audio_period_u32 slot_count, period_samples, sample_rate_hz, valid_bits,
      min_ready;
  asr_audio_period_u64 recovery_budget_ns;
};
struct asr_audio_period_slot_config {
  asr_audio_period_u64 buffer_handle, allocation_generation, capacity_bytes;
};
struct asr_audio_period_id {
  asr_audio_period_u64 capture_epoch, sequence, allocation_generation;
  asr_audio_period_u32 slot;
};
struct asr_audio_period_lease_id {
  struct asr_audio_period_id period;
  asr_audio_period_u64 serial;
};
struct asr_audio_period_lease {
  struct asr_audio_period_lease_id key;
  asr_audio_period_u64 buffer_handle, offset_bytes, length_bytes,
      first_sample_index;
  asr_audio_period_u32 sample_count, sample_rate_hz, valid_bits, flags;
};
struct asr_audio_period_event {
  struct asr_audio_period_id id;
  asr_audio_period_u64 cookie, actual_bytes;
  asr_audio_period_u32 outcome, raw_status;
};
struct asr_audio_period_view {
  asr_audio_period_u64 capture_epoch, next_sequence, expected_sequence,
      recovery_deadline_ns;
  asr_audio_period_u32 phase, epoch_valid, closing, reason, first_reason,
      raw_status, stop_proofs;
  asr_audio_period_u32 slot_count, available_slots, queued_slots, device_slots,
      complete_slots, cpu_owned_slots;
  asr_audio_period_u32 descriptor_refs, lease_refs, reusable_slots,
      release_allowed;
  asr_audio_period_u64 published_periods, released_leases, stale_events,
      duplicates, conflicts;
};
struct asr_audio_period_slot_view {
  struct asr_audio_period_id id;
  asr_audio_period_u64 buffer_handle, capacity_bytes, cookie, lease_id,
      actual_bytes;
  asr_audio_period_u32 state, descriptor_ref, completion_seen, completion_valid,
      lease_active, reusable;
};
struct asr_audio_period_slot {
  struct asr_audio_period_slot_view v;
  struct asr_audio_period_lease_id last_released;
  asr_audio_period_u32 completion_outcome;
};
struct asr_audio_period_state {
  struct asr_audio_period_cfg cfg;
  struct asr_audio_period_view v;
  struct asr_audio_period_slot *slots;
  asr_audio_period_u64 last_now_ns, next_lease_serial;
  asr_audio_period_u32 initialized;
};
enum asr_audio_period_rc asr_audio_period_init(
    struct asr_audio_period_state *, const struct asr_audio_period_cfg *,
    struct asr_audio_period_slot *, const struct asr_audio_period_slot_config *,
    asr_audio_period_u64);
enum asr_audio_period_rc
asr_audio_period_begin_epoch(struct asr_audio_period_state *,
                             asr_audio_period_u64, asr_audio_period_u64);
enum asr_audio_period_rc asr_audio_period_queue(struct asr_audio_period_state *,
                                                asr_audio_period_u32,
                                                asr_audio_period_u64,
                                                struct asr_audio_period_id *);
enum asr_audio_period_rc
asr_audio_period_bind_cookie(struct asr_audio_period_state *,
                             const struct asr_audio_period_id *,
                             asr_audio_period_u64, asr_audio_period_u64);
enum asr_audio_period_rc
asr_audio_period_device(struct asr_audio_period_state *,
                        const struct asr_audio_period_id *,
                        asr_audio_period_u64);
enum asr_audio_period_rc asr_audio_period_run(struct asr_audio_period_state *,
                                              asr_audio_period_u64,
                                              asr_audio_period_u32,
                                              asr_audio_period_u64);
enum asr_audio_period_rc
asr_audio_period_complete(struct asr_audio_period_state *,
                          const struct asr_audio_period_event *,
                          asr_audio_period_u64);
enum asr_audio_period_rc
asr_audio_period_acquire(struct asr_audio_period_state *, asr_audio_period_u64,
                         struct asr_audio_period_lease *);
enum asr_audio_period_rc
asr_audio_period_release(struct asr_audio_period_state *,
                         const struct asr_audio_period_lease_id *,
                         asr_audio_period_u64);
enum asr_audio_period_rc
asr_audio_period_retire_descriptor(struct asr_audio_period_state *,
                                   const struct asr_audio_period_id *,
                                   asr_audio_period_u64);
enum asr_audio_period_rc
asr_audio_period_invalidate(struct asr_audio_period_state *,
                            asr_audio_period_u64, asr_audio_period_u32,
                            asr_audio_period_u32, asr_audio_period_u64);
enum asr_audio_period_rc asr_audio_period_close(struct asr_audio_period_state *,
                                                asr_audio_period_u64);
enum asr_audio_period_rc asr_audio_period_tick(struct asr_audio_period_state *,
                                               asr_audio_period_u64);
enum asr_audio_period_rc
asr_audio_period_stop_proof(struct asr_audio_period_state *,
                            asr_audio_period_u64, asr_audio_period_u32,
                            asr_audio_period_u64);
void asr_audio_period_observe(const struct asr_audio_period_state *,
                              struct asr_audio_period_view *);
enum asr_audio_period_rc
asr_audio_period_observe_slot(const struct asr_audio_period_state *,
                              asr_audio_period_u32,
                              struct asr_audio_period_slot_view *);
#endif
