/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_MIC_FINITE_SESSION_H
#define ASR_MIC_FINITE_SESSION_H
#include "asr_audio_period.h"
#ifdef __KERNEL__
#include <linux/types.h>
typedef u32 asr_mic_finite_u32;
typedef u64 asr_mic_finite_u64;
#else
#include <stdint.h>
typedef uint32_t asr_mic_finite_u32;
typedef uint64_t asr_mic_finite_u64;
#endif
/* Caller allocates and serializes this pure state machine. */
enum asr_mic_finite_rc {
  ASR_MIC_FINITE_RC_OK = 0,
  ASR_MIC_FINITE_RC_INVALID = 1,
  ASR_MIC_FINITE_RC_STALE = 2,
  ASR_MIC_FINITE_RC_BUSY = 3,
  ASR_MIC_FINITE_RC_DUPLICATE = 4,
  ASR_MIC_FINITE_RC_CONFLICT = 5,
  ASR_MIC_FINITE_RC_OFFLINE = 6,
  ASR_MIC_FINITE_RC_TERMINAL = 7
};
enum asr_mic_finite_phase {
  ASR_MIC_FINITE_PHASE_UNINITIALIZED = 0,
  ASR_MIC_FINITE_PHASE_CONFIG = 1,
  ASR_MIC_FINITE_PHASE_ARM = 2,
  ASR_MIC_FINITE_PHASE_CAPTURE = 3,
  ASR_MIC_FINITE_PHASE_COPY = 4,
  ASR_MIC_FINITE_PHASE_CLEANUP = 5,
  ASR_MIC_FINITE_PHASE_PUBLISH_READY = 6,
  ASR_MIC_FINITE_PHASE_TERMINAL = 7
};
enum asr_mic_finite_action {
  ASR_MIC_FINITE_ACTION_NONE = 0,
  ASR_MIC_FINITE_ACTION_CONFIG = 1,
  ASR_MIC_FINITE_ACTION_PREPARE = 2,
  ASR_MIC_FINITE_ACTION_ISSUE = 3,
  ASR_MIC_FINITE_ACTION_START = 4,
  ASR_MIC_FINITE_ACTION_COPY = 5,
  ASR_MIC_FINITE_ACTION_STOP = 6,
  ASR_MIC_FINITE_ACTION_RESET = 7,
  ASR_MIC_FINITE_ACTION_RELEASE = 8
};
enum asr_mic_finite_outcome {
  ASR_MIC_FINITE_OUTCOME_OK = 0,
  ASR_MIC_FINITE_OUTCOME_FAILED = 1,
  ASR_MIC_FINITE_OUTCOME_SKIPPED = 2
};
enum asr_mic_finite_result {
  ASR_MIC_FINITE_RESULT_PENDING = 0,
  ASR_MIC_FINITE_RESULT_SUCCESS = 1,
  ASR_MIC_FINITE_RESULT_ERROR = 2,
  ASR_MIC_FINITE_RESULT_CANCELLED = 3,
  ASR_MIC_FINITE_RESULT_TIMEOUT = 4,
  ASR_MIC_FINITE_RESULT_OFFLINE = 5
};
enum asr_mic_finite_reason {
  ASR_MIC_FINITE_REASON_NONE = 0,
  ASR_MIC_FINITE_REASON_CONFIG = 1,
  ASR_MIC_FINITE_REASON_DMA = 2,
  ASR_MIC_FINITE_REASON_SOURCE = 3,
  ASR_MIC_FINITE_REASON_COUNTS = 4,
  ASR_MIC_FINITE_REASON_CRC = 5,
  ASR_MIC_FINITE_REASON_FORMAT = 6,
  ASR_MIC_FINITE_REASON_PROTOCOL = 7,
  ASR_MIC_FINITE_REASON_COPY = 8,
  ASR_MIC_FINITE_REASON_RESOURCE = 9,
  ASR_MIC_FINITE_REASON_COUNTER = 10,
  ASR_MIC_FINITE_REASON_STOP = 11
};
enum asr_mic_finite_trigger {
  ASR_MIC_FINITE_TRIGGER_NONE = 0,
  ASR_MIC_FINITE_TRIGGER_NORMAL = 1,
  ASR_MIC_FINITE_TRIGGER_ERROR = 2,
  ASR_MIC_FINITE_TRIGGER_CANCEL = 3,
  ASR_MIC_FINITE_TRIGGER_TIMEOUT = 4
};
enum asr_mic_finite_cleanup {
  ASR_MIC_FINITE_CLEANUP_NEED_STOP = 0,
  ASR_MIC_FINITE_CLEANUP_NEED_RESET = 1,
  ASR_MIC_FINITE_CLEANUP_NEED_RELEASE = 2,
  ASR_MIC_FINITE_CLEANUP_RELEASED = 3
};
#define ASR_MIC_FINITE_F_CODEC_READY 1u
#define ASR_MIC_FINITE_F_RESET_READY 2u
#define ASR_MIC_FINITE_F_WINDOW_VALID 4u
#define ASR_MIC_FINITE_F_DMA_ARMED 8u
#define ASR_MIC_FINITE_F_START_ACCEPTED 16u
#define ASR_MIC_FINITE_F_SOURCE_CLOSED 32u
#define ASR_MIC_FINITE_F_DRAINED 64u
#define ASR_MIC_FINITE_F_SOURCE_VALID 128u
#define ASR_MIC_FINITE_F_CLOCK_VALID 256u
#define ASR_MIC_FINITE_F_CALLBACKS_DRAINED 512u
#define ASR_MIC_FINITE_F_GUARDS_OK 1024u
#define ASR_MIC_FINITE_F_PCM_OK 2048u
#define ASR_MIC_FINITE_F_ARCHIVE_SEALED 4096u
#define ASR_MIC_FINITE_F_DMA_QUIET 8192u
#define ASR_MIC_FINITE_F_SOURCE_QUIET 16384u
#define ASR_MIC_FINITE_F_STREAM_CLEAR 32768u
#define ASR_MIC_FINITE_F_RESOURCES_RELEASED 65536u
#define ASR_MIC_FINITE_F_ALL 131071u
struct asr_mic_finite_id {
  asr_mic_finite_u64 session_id, capture_epoch;
};
struct asr_mic_finite_cfg {
  struct asr_mic_finite_id id;
  asr_mic_finite_u32 period_samples, period_count;
  asr_mic_finite_u64 config_budget_ns, arm_budget_ns, capture_budget_ns,
      cleanup_budget_ns;
};
struct asr_mic_finite_ticket {
  struct asr_mic_finite_id id;
  asr_mic_finite_u64 serial;
  asr_mic_finite_u32 action;
};
struct asr_mic_finite_facts {
  asr_mic_finite_u32 flags, error_mask;
  struct asr_audio_period_view period;
  asr_mic_finite_u64 source_count, push_count, drop_count, axis_count,
      ref_sample_count;
  asr_mic_finite_u32 axis_packets, source_crc32, axis_crc32, cpu_crc32;
  asr_mic_finite_u64 archive_bytes;
  asr_mic_finite_u32 copied_periods, released_periods, invalid_words,
      guard_errors;
  asr_mic_finite_u32 dma_buffers, callback_refs, executor_refs, channel_refs;
};
struct asr_mic_finite_view {
  struct asr_mic_finite_id id;
  asr_mic_finite_u32 phase, result, first_error_reason, first_error_raw,
      first_trigger, cleanup_step;
  asr_mic_finite_u32 prepared, issued, start_accepted, capture_ready,
      record_sealed, record_published, cancel_requested, execution_expired,
      device_offline, release_allowed, resources_released, inflight_action;
  asr_mic_finite_u64 inflight_serial, config_deadline_ns, arm_deadline_ns,
      capture_deadline_ns, cleanup_deadline_ns, next_deadline_ns,
      expected_samples, expected_bytes, publication_count, stale_events,
      duplicate_events;
};
struct asr_mic_finite_session {
  struct asr_mic_finite_cfg cfg;
  struct asr_mic_finite_view v;
  struct asr_mic_finite_facts captured;
  asr_mic_finite_u64 last_now_ns, next_serial, baseline_published,
      baseline_released;
  asr_mic_finite_u32 initialized;
};
enum asr_mic_finite_rc asr_mic_finite_session_init(
    struct asr_mic_finite_session *, const struct asr_mic_finite_cfg *,
    const struct asr_audio_period_view *, asr_mic_finite_u64);
enum asr_mic_finite_rc asr_mic_finite_session_claim(
    struct asr_mic_finite_session *, const struct asr_mic_finite_id *,
    asr_mic_finite_u32, asr_mic_finite_u64, struct asr_mic_finite_ticket *);
enum asr_mic_finite_rc asr_mic_finite_session_complete(
    struct asr_mic_finite_session *, const struct asr_mic_finite_ticket *,
    asr_mic_finite_u32, asr_mic_finite_u32, asr_mic_finite_u32,
    const struct asr_mic_finite_facts *, asr_mic_finite_u64);
enum asr_mic_finite_rc asr_mic_finite_session_capture(
    struct asr_mic_finite_session *, const struct asr_mic_finite_id *,
    const struct asr_mic_finite_facts *, asr_mic_finite_u64);
enum asr_mic_finite_rc asr_mic_finite_session_fail(
    struct asr_mic_finite_session *, const struct asr_mic_finite_id *,
    asr_mic_finite_u32, asr_mic_finite_u32, asr_mic_finite_u64);
enum asr_mic_finite_rc
asr_mic_finite_session_cancel(struct asr_mic_finite_session *,
                              const struct asr_mic_finite_id *,
                              asr_mic_finite_u64);
enum asr_mic_finite_rc
asr_mic_finite_session_tick(struct asr_mic_finite_session *,
                            asr_mic_finite_u64);
enum asr_mic_finite_rc
asr_mic_finite_session_publish(struct asr_mic_finite_session *,
                               const struct asr_mic_finite_id *,
                               asr_mic_finite_u64);
void asr_mic_finite_session_observe(const struct asr_mic_finite_session *,
                                    struct asr_mic_finite_view *);
#endif
