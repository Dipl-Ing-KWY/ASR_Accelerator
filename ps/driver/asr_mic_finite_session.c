/* SPDX-License-Identifier: GPL-2.0 */
#include "asr_mic_finite_session.h"
#ifdef __KERNEL__
#include <linux/string.h>
#else
#include <string.h>
#endif
#define U64MAX (~(asr_mic_finite_u64)0)
#define HAS(f, mask) (((f)->flags & (mask)) == (mask))
#define NORMAL(a)                                                              \
  ((a) >= ASR_MIC_FINITE_ACTION_CONFIG && (a) <= ASR_MIC_FINITE_ACTION_COPY)
static int same_id(const struct asr_mic_finite_id *a,
                   const struct asr_mic_finite_id *b) {
  return a->session_id == b->session_id && a->capture_epoch == b->capture_epoch;
}
static void inc(asr_mic_finite_u64 *v) {
  if (*v != U64MAX)
    ++*v;
}
static int add(asr_mic_finite_u64 a, asr_mic_finite_u64 b,
               asr_mic_finite_u64 *r) {
  if (a > U64MAX - b)
    return 0;
  *r = a + b;
  return 1;
}
static void offline(struct asr_mic_finite_session *s) {
  s->v.phase = ASR_MIC_FINITE_PHASE_TERMINAL;
  s->v.result = ASR_MIC_FINITE_RESULT_OFFLINE;
  s->v.device_offline = 1;
  s->v.record_published = 0;
  s->v.next_deadline_ns = 0;
}
static void cleanup(struct asr_mic_finite_session *s,
                    asr_mic_finite_u32 trigger, asr_mic_finite_u64 now) {
  if (s->v.first_trigger)
    return;
  s->v.first_trigger = trigger;
  s->v.cleanup_step = ASR_MIC_FINITE_CLEANUP_NEED_STOP;
  if (!add(now, s->cfg.cleanup_budget_ns, &s->v.cleanup_deadline_ns)) {
    offline(s);
    return;
  }
  s->v.phase = ASR_MIC_FINITE_PHASE_CLEANUP;
  s->v.next_deadline_ns = s->v.cleanup_deadline_ns;
}
static void error(struct asr_mic_finite_session *s, asr_mic_finite_u32 reason,
                  asr_mic_finite_u32 raw, asr_mic_finite_u64 now) {
  if (!s->v.first_error_reason) {
    s->v.first_error_reason = reason;
    s->v.first_error_raw = raw;
  }
  cleanup(s, ASR_MIC_FINITE_TRIGGER_ERROR, now);
}
static void advance(struct asr_mic_finite_session *s, asr_mic_finite_u64 now) {
  s->last_now_ns = now;
  if (s->v.device_offline)
    return;
  if ((s->v.phase == ASR_MIC_FINITE_PHASE_CLEANUP ||
       s->v.phase == ASR_MIC_FINITE_PHASE_PUBLISH_READY) &&
      now >= s->v.cleanup_deadline_ns) {
    offline(s);
    return;
  }
  if ((s->v.phase == ASR_MIC_FINITE_PHASE_CONFIG ||
       s->v.phase == ASR_MIC_FINITE_PHASE_ARM ||
       s->v.phase == ASR_MIC_FINITE_PHASE_CAPTURE ||
       s->v.phase == ASR_MIC_FINITE_PHASE_COPY) &&
      now >= s->v.next_deadline_ns) {
    s->v.execution_expired = 1;
    cleanup(s, ASR_MIC_FINITE_TRIGGER_TIMEOUT, now);
  }
}
static int good_period(const struct asr_mic_finite_session *s,
                       const struct asr_audio_period_view *p) {
  return p->capture_epoch == s->cfg.id.capture_epoch &&
         p->slot_count == s->cfg.period_count;
}
static int empty_period(const struct asr_mic_finite_session *s,
                        const struct asr_audio_period_view *p) {
  return good_period(s, p) && p->phase == ASR_AUDIO_PERIOD_PHASE_PREPARING &&
         p->epoch_valid == 1 && p->available_slots == s->cfg.period_count &&
         !p->queued_slots && !p->device_slots && !p->complete_slots &&
         !p->cpu_owned_slots && !p->descriptor_refs && !p->lease_refs;
}
static int device_period(const struct asr_mic_finite_session *s,
                         const struct asr_audio_period_view *p,
                         asr_mic_finite_u32 phase) {
  return good_period(s, p) && p->phase == phase && p->epoch_valid == 1 &&
         p->device_slots == s->cfg.period_count &&
         p->descriptor_refs == s->cfg.period_count && !p->available_slots &&
         !p->queued_slots && !p->complete_slots && !p->cpu_owned_slots &&
         !p->lease_refs;
}
static int cleared_period(const struct asr_mic_finite_session *s,
                          const struct asr_audio_period_view *p) {
  return good_period(s, p) &&
         (p->phase == ASR_AUDIO_PERIOD_PHASE_CLOSED ||
          (s->v.device_offline &&
           p->phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE)) &&
         p->stop_proofs == ASR_AUDIO_PERIOD_PROOF_ALL && p->release_allowed &&
         !p->descriptor_refs && !p->lease_refs;
}
static int capture_period_valid(const struct asr_mic_finite_session *s,
                                const struct asr_mic_finite_facts *f) {
  const struct asr_audio_period_view *p = &f->period;
  return good_period(s, p) && p->phase == ASR_AUDIO_PERIOD_PHASE_RUNNING &&
         p->epoch_valid && p->complete_slots == s->cfg.period_count &&
         !p->available_slots && !p->queued_slots && !p->device_slots &&
         !p->cpu_owned_slots && !p->lease_refs &&
         (!p->descriptor_refs || p->descriptor_refs == s->cfg.period_count) &&
         !f->callback_refs;
}
static asr_mic_finite_u32 check_capture(const struct asr_mic_finite_session *s,
                                        const struct asr_mic_finite_facts *f) {
  if (f->error_mask)
    return ASR_MIC_FINITE_REASON_SOURCE;
  if (!capture_period_valid(s, f))
    return ASR_MIC_FINITE_REASON_PROTOCOL;
  if (f->source_count != s->v.expected_samples ||
      f->push_count != s->v.expected_samples ||
      f->axis_count != s->v.expected_samples ||
      f->ref_sample_count != s->v.expected_samples || f->drop_count ||
      f->axis_packets != s->cfg.period_count)
    return ASR_MIC_FINITE_REASON_COUNTS;
  if (f->source_crc32 != f->axis_crc32)
    return ASR_MIC_FINITE_REASON_CRC;
  return 0;
}
static asr_mic_finite_u32 check_action(const struct asr_mic_finite_session *s,
                                       asr_mic_finite_u32 a,
                                       const struct asr_mic_finite_facts *f) {
  const struct asr_audio_period_view *p = &f->period;
  asr_mic_finite_u32 n = s->cfg.period_count;
  if (f->error_mask)
    return ASR_MIC_FINITE_REASON_SOURCE;
  switch (a) {
  case ASR_MIC_FINITE_ACTION_CONFIG:
    if (!HAS(f, ASR_MIC_FINITE_F_CODEC_READY | ASR_MIC_FINITE_F_RESET_READY |
                    ASR_MIC_FINITE_F_WINDOW_VALID))
      return ASR_MIC_FINITE_REASON_CONFIG;
    return empty_period(s, p) ? 0 : ASR_MIC_FINITE_REASON_PROTOCOL;
  case ASR_MIC_FINITE_ACTION_PREPARE:
    return device_period(s, p, ASR_AUDIO_PERIOD_PHASE_PREPARING)
               ? 0
               : ASR_MIC_FINITE_REASON_PROTOCOL;
  case ASR_MIC_FINITE_ACTION_ISSUE:
    return HAS(f, ASR_MIC_FINITE_F_DMA_ARMED) &&
                   device_period(s, p, ASR_AUDIO_PERIOD_PHASE_RUNNING)
               ? 0
               : ASR_MIC_FINITE_REASON_PROTOCOL;
  case ASR_MIC_FINITE_ACTION_START:
    return HAS(f, ASR_MIC_FINITE_F_START_ACCEPTED) && good_period(s, p) &&
                   p->phase == ASR_AUDIO_PERIOD_PHASE_RUNNING && p->epoch_valid
               ? 0
               : ASR_MIC_FINITE_REASON_PROTOCOL;
  case ASR_MIC_FINITE_ACTION_COPY:
    if (!HAS(f, ASR_MIC_FINITE_F_GUARDS_OK | ASR_MIC_FINITE_F_PCM_OK |
                    ASR_MIC_FINITE_F_ARCHIVE_SEALED) ||
        !good_period(s, p) || p->phase != ASR_AUDIO_PERIOD_PHASE_RUNNING ||
        !p->epoch_valid || p->published_periods != s->baseline_published + n ||
        p->released_leases != s->baseline_released + n ||
        p->available_slots != n || p->queued_slots || p->device_slots ||
        p->complete_slots || p->cpu_owned_slots || p->descriptor_refs ||
        p->lease_refs)
      return ASR_MIC_FINITE_REASON_PROTOCOL;
    if (f->archive_bytes != s->v.expected_bytes || f->copied_periods != n ||
        f->released_periods != n)
      return ASR_MIC_FINITE_REASON_COUNTS;
    if (f->cpu_crc32 != s->captured.source_crc32)
      return ASR_MIC_FINITE_REASON_CRC;
    if (f->invalid_words || f->guard_errors)
      return ASR_MIC_FINITE_REASON_FORMAT;
    return 0;
  case ASR_MIC_FINITE_ACTION_STOP:
    return HAS(f, ASR_MIC_FINITE_F_DMA_QUIET |
                      ASR_MIC_FINITE_F_CALLBACKS_DRAINED) &&
                   good_period(s, p) &&
                   (p->phase == ASR_AUDIO_PERIOD_PHASE_RECOVERING ||
                    p->phase == ASR_AUDIO_PERIOD_PHASE_CLOSED ||
                    p->phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE) &&
                   (p->stop_proofs &
                    (ASR_AUDIO_PERIOD_PROOF_DMA_QUIET |
                     ASR_AUDIO_PERIOD_PROOF_CALLBACKS_DRAINED)) ==
                       (ASR_AUDIO_PERIOD_PROOF_DMA_QUIET |
                        ASR_AUDIO_PERIOD_PROOF_CALLBACKS_DRAINED) &&
                   !f->callback_refs && !f->executor_refs
               ? 0
               : ASR_MIC_FINITE_REASON_PROTOCOL;
  case ASR_MIC_FINITE_ACTION_RESET:
    return HAS(f, ASR_MIC_FINITE_F_SOURCE_QUIET |
                      ASR_MIC_FINITE_F_STREAM_CLEAR |
                      ASR_MIC_FINITE_F_RESET_READY) &&
                   cleared_period(s, p) && !f->callback_refs &&
                   !f->executor_refs
               ? 0
               : ASR_MIC_FINITE_REASON_PROTOCOL;
  case ASR_MIC_FINITE_ACTION_RELEASE:
    return HAS(f, ASR_MIC_FINITE_F_RESOURCES_RELEASED) &&
                   cleared_period(s, p) && !f->dma_buffers &&
                   !f->callback_refs && !f->executor_refs && !f->channel_refs
               ? 0
               : ASR_MIC_FINITE_REASON_PROTOCOL;
  default:
    return ASR_MIC_FINITE_REASON_PROTOCOL;
  }
}
static enum asr_mic_finite_rc valid_id(struct asr_mic_finite_session *s,
                                       const struct asr_mic_finite_id *id,
                                       asr_mic_finite_u64 now) {
  if (!s || !s->initialized || !id || !id->session_id || !id->capture_epoch ||
      now < s->last_now_ns)
    return ASR_MIC_FINITE_RC_INVALID;
  if (!same_id(id, &s->v.id)) {
    inc(&s->v.stale_events);
    return ASR_MIC_FINITE_RC_STALE;
  }
  return ASR_MIC_FINITE_RC_OK;
}
enum asr_mic_finite_rc asr_mic_finite_session_init(
    struct asr_mic_finite_session *s, const struct asr_mic_finite_cfg *cfg,
    const struct asr_audio_period_view *p, asr_mic_finite_u64 now) {
  asr_mic_finite_u64 l, deadline;
  if (!s || !cfg || !p)
    return ASR_MIC_FINITE_RC_INVALID;
  if (s->initialized)
    return ASR_MIC_FINITE_RC_BUSY;
  l = (asr_mic_finite_u64)cfg->period_samples * cfg->period_count;
  if (!cfg->id.session_id || !cfg->id.capture_epoch || !cfg->period_samples ||
      !cfg->period_count || l < 2 || l > (U64MAX >> 2) ||
      !cfg->config_budget_ns || !cfg->arm_budget_ns ||
      !cfg->capture_budget_ns || !cfg->cleanup_budget_ns ||
      !add(now, cfg->config_budget_ns, &deadline))
    return ASR_MIC_FINITE_RC_INVALID;
  if (p->capture_epoch != cfg->id.capture_epoch ||
      p->slot_count != cfg->period_count ||
      p->phase != ASR_AUDIO_PERIOD_PHASE_PREPARING || p->epoch_valid != 1 ||
      p->available_slots != cfg->period_count || p->queued_slots ||
      p->device_slots || p->complete_slots || p->cpu_owned_slots ||
      p->descriptor_refs || p->lease_refs ||
      p->published_periods != p->released_leases ||
      p->published_periods > U64MAX - cfg->period_count)
    return ASR_MIC_FINITE_RC_INVALID;
  memset(s, 0, sizeof(*s));
  s->cfg = *cfg;
  s->initialized = 1;
  s->last_now_ns = now;
  s->next_serial = 1;
  s->baseline_published = p->published_periods;
  s->baseline_released = p->released_leases;
  s->v.id = cfg->id;
  s->v.phase = ASR_MIC_FINITE_PHASE_CONFIG;
  s->v.config_deadline_ns = deadline;
  s->v.next_deadline_ns = deadline;
  s->v.expected_samples = l;
  s->v.expected_bytes = l << 2;
  return ASR_MIC_FINITE_RC_OK;
}
enum asr_mic_finite_rc
asr_mic_finite_session_claim(struct asr_mic_finite_session *s,
                             const struct asr_mic_finite_id *id,
                             asr_mic_finite_u32 a, asr_mic_finite_u64 now,
                             struct asr_mic_finite_ticket *out) {
  enum asr_mic_finite_rc rc;
  int allowed = 0, was_offline;
  asr_mic_finite_u64 deadline;
  if (!out || a < 1 || a > 8)
    return ASR_MIC_FINITE_RC_INVALID;
  rc = valid_id(s, id, now);
  if (rc)
    return rc;
  was_offline = s->v.device_offline;
  advance(s, now);
  if (!was_offline && s->v.device_offline)
    return ASR_MIC_FINITE_RC_OFFLINE;
  if (s->v.phase == ASR_MIC_FINITE_PHASE_TERMINAL && !s->v.device_offline)
    return ASR_MIC_FINITE_RC_TERMINAL;
  if (s->v.device_offline && NORMAL(a))
    return ASR_MIC_FINITE_RC_OFFLINE;
  if (s->v.inflight_action)
    return ASR_MIC_FINITE_RC_BUSY;
  if (a == ASR_MIC_FINITE_ACTION_CONFIG)
    allowed = s->v.phase == ASR_MIC_FINITE_PHASE_CONFIG;
  else if (a == ASR_MIC_FINITE_ACTION_PREPARE)
    allowed = s->v.phase == ASR_MIC_FINITE_PHASE_ARM && !s->v.prepared;
  else if (a == ASR_MIC_FINITE_ACTION_ISSUE)
    allowed =
        s->v.phase == ASR_MIC_FINITE_PHASE_ARM && s->v.prepared && !s->v.issued;
  else if (a == ASR_MIC_FINITE_ACTION_START)
    allowed = s->v.phase == ASR_MIC_FINITE_PHASE_ARM && s->v.issued;
  else if (a == ASR_MIC_FINITE_ACTION_COPY)
    allowed = s->v.phase == ASR_MIC_FINITE_PHASE_CAPTURE &&
              s->v.start_accepted && s->v.capture_ready;
  else if (s->v.phase == ASR_MIC_FINITE_PHASE_CLEANUP || s->v.device_offline)
    allowed = (a == ASR_MIC_FINITE_ACTION_STOP &&
               s->v.cleanup_step == ASR_MIC_FINITE_CLEANUP_NEED_STOP) ||
              (a == ASR_MIC_FINITE_ACTION_RESET &&
               s->v.cleanup_step == ASR_MIC_FINITE_CLEANUP_NEED_RESET) ||
              (a == ASR_MIC_FINITE_ACTION_RELEASE &&
               s->v.cleanup_step == ASR_MIC_FINITE_CLEANUP_NEED_RELEASE &&
               s->v.release_allowed);
  if (!allowed)
    return ASR_MIC_FINITE_RC_BUSY;
  if (!s->next_serial) {
    if (!s->v.device_offline)
      error(s, ASR_MIC_FINITE_REASON_COUNTER, 0, now);
    return s->v.device_offline ? ASR_MIC_FINITE_RC_OFFLINE
                               : ASR_MIC_FINITE_RC_BUSY;
  }
  if (a == ASR_MIC_FINITE_ACTION_START) {
    if (!add(now, s->cfg.capture_budget_ns, &deadline)) {
      error(s, ASR_MIC_FINITE_REASON_COUNTER, 0, now);
      return s->v.device_offline ? ASR_MIC_FINITE_RC_OFFLINE
                                 : ASR_MIC_FINITE_RC_BUSY;
    }
    s->v.capture_deadline_ns = deadline;
    s->v.next_deadline_ns = deadline;
    s->v.phase = ASR_MIC_FINITE_PHASE_CAPTURE;
  } else if (a == ASR_MIC_FINITE_ACTION_COPY)
    s->v.phase = ASR_MIC_FINITE_PHASE_COPY;
  s->v.inflight_action = a;
  s->v.inflight_serial = s->next_serial;
  if (s->next_serial == U64MAX)
    s->next_serial = 0;
  else
    ++s->next_serial;
  out->id = *id;
  out->serial = s->v.inflight_serial;
  out->action = a;
  return ASR_MIC_FINITE_RC_OK;
}
static void period_offline(struct asr_mic_finite_session *s,
                           const struct asr_mic_finite_facts *f,
                           asr_mic_finite_u64 now) {
  if (f && good_period(s, &f->period) &&
      f->period.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE &&
      !s->v.device_offline) {
    if (!s->v.first_error_reason) {
      s->v.first_error_reason = ASR_MIC_FINITE_REASON_STOP;
      s->v.first_error_raw = f->period.raw_status;
    }
    cleanup(s, ASR_MIC_FINITE_TRIGGER_ERROR, now);
    offline(s);
  }
}
static int same_capture(const struct asr_mic_finite_facts *a,
                        const struct asr_mic_finite_facts *b) {
  return a->flags == b->flags && a->error_mask == b->error_mask &&
         a->source_count == b->source_count && a->push_count == b->push_count &&
         a->drop_count == b->drop_count && a->axis_count == b->axis_count &&
         a->ref_sample_count == b->ref_sample_count &&
         a->axis_packets == b->axis_packets &&
         a->source_crc32 == b->source_crc32 && a->axis_crc32 == b->axis_crc32;
}
enum asr_mic_finite_rc asr_mic_finite_session_capture(
    struct asr_mic_finite_session *s, const struct asr_mic_finite_id *id,
    const struct asr_mic_finite_facts *f, asr_mic_finite_u64 now) {
  const asr_mic_finite_u32 required =
      ASR_MIC_FINITE_F_SOURCE_CLOSED | ASR_MIC_FINITE_F_DRAINED |
      ASR_MIC_FINITE_F_SOURCE_VALID | ASR_MIC_FINITE_F_CLOCK_VALID |
      ASR_MIC_FINITE_F_CALLBACKS_DRAINED;
  enum asr_mic_finite_rc rc;
  asr_mic_finite_u32 why;
  if (!f || (f->flags & ~ASR_MIC_FINITE_F_ALL))
    return ASR_MIC_FINITE_RC_INVALID;
  rc = valid_id(s, id, now);
  if (rc)
    return rc;
  if (s->v.phase == ASR_MIC_FINITE_PHASE_TERMINAL && !s->v.device_offline)
    return ASR_MIC_FINITE_RC_TERMINAL;
  why = 0;
  if (!s->v.device_offline && f->error_mask &&
      (s->v.phase == ASR_MIC_FINITE_PHASE_CAPTURE ||
       s->v.phase == ASR_MIC_FINITE_PHASE_COPY)) {
    why = ASR_MIC_FINITE_REASON_SOURCE;
    error(s, why, f->error_mask, now);
  }
  period_offline(s, f, now);
  if (why) {
    advance(s, now);
    return ASR_MIC_FINITE_RC_CONFLICT;
  }
  if (s->v.device_offline) {
    advance(s, now);
    return ASR_MIC_FINITE_RC_OFFLINE;
  }
  if (s->v.phase != ASR_MIC_FINITE_PHASE_CAPTURE &&
      s->v.phase != ASR_MIC_FINITE_PHASE_COPY) {
    advance(s, now);
    return s->v.device_offline ? ASR_MIC_FINITE_RC_OFFLINE
                               : ASR_MIC_FINITE_RC_BUSY;
  }
  if (s->v.capture_ready &&
      (!good_period(s, &f->period) ||
       f->period.phase != ASR_AUDIO_PERIOD_PHASE_RUNNING ||
       !f->period.epoch_valid)) {
    error(s, ASR_MIC_FINITE_REASON_PROTOCOL, 0, now);
    advance(s, now);
    return ASR_MIC_FINITE_RC_CONFLICT;
  }
  if (s->v.capture_ready) {
    if (same_capture(&s->captured, f)) {
      inc(&s->v.duplicate_events);
      advance(s, now);
      return ASR_MIC_FINITE_RC_DUPLICATE;
    }
    error(s, ASR_MIC_FINITE_REASON_PROTOCOL, 0, now);
    advance(s, now);
    return ASR_MIC_FINITE_RC_CONFLICT;
  }
  if (!HAS(f, required)) {
    advance(s, now);
    return s->v.device_offline ? ASR_MIC_FINITE_RC_OFFLINE
                               : ASR_MIC_FINITE_RC_BUSY;
  }
  why = check_capture(s, f);
  if (why) {
    error(s, why, 0, now);
    advance(s, now);
    return ASR_MIC_FINITE_RC_CONFLICT;
  }
  advance(s, now);
  if (s->v.phase != ASR_MIC_FINITE_PHASE_CAPTURE &&
      s->v.phase != ASR_MIC_FINITE_PHASE_COPY)
    return s->v.device_offline ? ASR_MIC_FINITE_RC_OFFLINE
                               : ASR_MIC_FINITE_RC_BUSY;
  s->captured = *f;
  s->v.capture_ready = 1;
  return ASR_MIC_FINITE_RC_OK;
}
enum asr_mic_finite_rc asr_mic_finite_session_complete(
    struct asr_mic_finite_session *s, const struct asr_mic_finite_ticket *t,
    asr_mic_finite_u32 outcome, asr_mic_finite_u32 reason,
    asr_mic_finite_u32 raw, const struct asr_mic_finite_facts *f,
    asr_mic_finite_u64 now) {
  enum asr_mic_finite_rc rc;
  asr_mic_finite_u32 why = 0, a;
  asr_mic_finite_u64 deadline;
  int discard;
  if (!t || !t->serial || t->action < 1 || t->action > 8 || outcome > 2 ||
      reason > ASR_MIC_FINITE_REASON_STOP ||
      (f && (f->flags & ~ASR_MIC_FINITE_F_ALL)))
    return ASR_MIC_FINITE_RC_INVALID;
  if ((outcome == ASR_MIC_FINITE_OUTCOME_OK && (reason || raw || !f)) ||
      (outcome == ASR_MIC_FINITE_OUTCOME_FAILED && !reason) ||
      (outcome == ASR_MIC_FINITE_OUTCOME_SKIPPED &&
       (reason || raw || !NORMAL(t->action))))
    return ASR_MIC_FINITE_RC_INVALID;
  rc = valid_id(s, &t->id, now);
  if (rc)
    return rc;
  if (!s->v.inflight_action || t->serial != s->v.inflight_serial) {
    inc(&s->v.stale_events);
    return ASR_MIC_FINITE_RC_STALE;
  }
  if (t->action != s->v.inflight_action) {
    if (!s->v.device_offline)
      error(s, ASR_MIC_FINITE_REASON_PROTOCOL, 0, now);
    advance(s, now);
    return ASR_MIC_FINITE_RC_CONFLICT;
  }
  if (outcome == ASR_MIC_FINITE_OUTCOME_SKIPPED &&
      !(s->v.phase == ASR_MIC_FINITE_PHASE_CLEANUP || s->v.device_offline))
    return ASR_MIC_FINITE_RC_INVALID;
  a = t->action;
  discard = NORMAL(a) &&
            (s->v.phase == ASR_MIC_FINITE_PHASE_CLEANUP || s->v.device_offline);
  if (outcome == ASR_MIC_FINITE_OUTCOME_FAILED && !s->v.device_offline)
    error(s, reason, raw, now);
  if (outcome == ASR_MIC_FINITE_OUTCOME_OK && !discard && f->error_mask &&
      !s->v.device_offline) {
    why = ASR_MIC_FINITE_REASON_SOURCE;
    error(s, why, f->error_mask, now);
  }
  if (f)
    period_offline(s, f, now);
  if (NORMAL(a) && s->v.device_offline)
    discard = 1;
  if (outcome == ASR_MIC_FINITE_OUTCOME_OK && !discard && !why) {
    why = check_action(s, a, f);
    if (why && !s->v.device_offline)
      error(s, why, why == ASR_MIC_FINITE_REASON_SOURCE ? f->error_mask : 0,
            now);
  }
  s->v.inflight_action = 0;
  s->v.inflight_serial = 0;
  advance(s, now);
  if (outcome != ASR_MIC_FINITE_OUTCOME_OK)
    return ASR_MIC_FINITE_RC_OK;
  if (why)
    return ASR_MIC_FINITE_RC_CONFLICT;
  if (discard)
    return ASR_MIC_FINITE_RC_OK;
  if (NORMAL(a) &&
      (s->v.phase == ASR_MIC_FINITE_PHASE_CLEANUP || s->v.device_offline))
    return ASR_MIC_FINITE_RC_OK;
  switch (a) {
  case ASR_MIC_FINITE_ACTION_CONFIG:
    if (!add(now, s->cfg.arm_budget_ns, &deadline)) {
      error(s, ASR_MIC_FINITE_REASON_COUNTER, 0, now);
      break;
    }
    s->v.arm_deadline_ns = deadline;
    s->v.next_deadline_ns = deadline;
    s->v.phase = ASR_MIC_FINITE_PHASE_ARM;
    break;
  case ASR_MIC_FINITE_ACTION_PREPARE:
    s->v.prepared = 1;
    break;
  case ASR_MIC_FINITE_ACTION_ISSUE:
    s->v.issued = 1;
    break;
  case ASR_MIC_FINITE_ACTION_START:
    s->v.start_accepted = 1;
    break;
  case ASR_MIC_FINITE_ACTION_COPY:
    s->v.record_sealed = 1;
    cleanup(s, ASR_MIC_FINITE_TRIGGER_NORMAL, now);
    break;
  case ASR_MIC_FINITE_ACTION_STOP:
    s->v.cleanup_step = ASR_MIC_FINITE_CLEANUP_NEED_RESET;
    break;
  case ASR_MIC_FINITE_ACTION_RESET:
    s->v.release_allowed = 1;
    s->v.cleanup_step = ASR_MIC_FINITE_CLEANUP_NEED_RELEASE;
    break;
  case ASR_MIC_FINITE_ACTION_RELEASE:
    s->v.resources_released = 1;
    s->v.cleanup_step = ASR_MIC_FINITE_CLEANUP_RELEASED;
    if (!s->v.device_offline)
      s->v.phase = ASR_MIC_FINITE_PHASE_PUBLISH_READY;
    break;
  }
  return ASR_MIC_FINITE_RC_OK;
}
enum asr_mic_finite_rc asr_mic_finite_session_fail(
    struct asr_mic_finite_session *s, const struct asr_mic_finite_id *id,
    asr_mic_finite_u32 reason, asr_mic_finite_u32 raw, asr_mic_finite_u64 now) {
  enum asr_mic_finite_rc rc;
  if (!reason || reason > ASR_MIC_FINITE_REASON_STOP)
    return ASR_MIC_FINITE_RC_INVALID;
  rc = valid_id(s, id, now);
  if (rc)
    return rc;
  if (s->v.phase == ASR_MIC_FINITE_PHASE_TERMINAL)
    return ASR_MIC_FINITE_RC_TERMINAL;
  error(s, reason, raw, now);
  advance(s, now);
  return ASR_MIC_FINITE_RC_OK;
}
enum asr_mic_finite_rc
asr_mic_finite_session_cancel(struct asr_mic_finite_session *s,
                              const struct asr_mic_finite_id *id,
                              asr_mic_finite_u64 now) {
  enum asr_mic_finite_rc rc = valid_id(s, id, now);
  if (rc)
    return rc;
  if (s->v.phase == ASR_MIC_FINITE_PHASE_TERMINAL)
    return ASR_MIC_FINITE_RC_TERMINAL;
  s->v.cancel_requested = 1;
  cleanup(s, ASR_MIC_FINITE_TRIGGER_CANCEL, now);
  advance(s, now);
  return ASR_MIC_FINITE_RC_OK;
}
enum asr_mic_finite_rc
asr_mic_finite_session_tick(struct asr_mic_finite_session *s,
                            asr_mic_finite_u64 now) {
  if (!s || !s->initialized || now < s->last_now_ns)
    return ASR_MIC_FINITE_RC_INVALID;
  if (s->v.phase == ASR_MIC_FINITE_PHASE_TERMINAL)
    return s->v.device_offline ? ASR_MIC_FINITE_RC_OFFLINE
                               : ASR_MIC_FINITE_RC_TERMINAL;
  advance(s, now);
  return s->v.device_offline ? ASR_MIC_FINITE_RC_OFFLINE : ASR_MIC_FINITE_RC_OK;
}
enum asr_mic_finite_rc
asr_mic_finite_session_publish(struct asr_mic_finite_session *s,
                               const struct asr_mic_finite_id *id,
                               asr_mic_finite_u64 now) {
  enum asr_mic_finite_rc rc = valid_id(s, id, now);
  if (rc)
    return rc;
  if (s->v.phase == ASR_MIC_FINITE_PHASE_TERMINAL)
    return ASR_MIC_FINITE_RC_TERMINAL;
  advance(s, now);
  if (s->v.device_offline)
    return ASR_MIC_FINITE_RC_TERMINAL;
  if (s->v.phase != ASR_MIC_FINITE_PHASE_PUBLISH_READY ||
      !s->v.resources_released)
    return ASR_MIC_FINITE_RC_BUSY;
  if (s->v.first_error_reason)
    s->v.result = ASR_MIC_FINITE_RESULT_ERROR;
  else if (s->v.cancel_requested)
    s->v.result = ASR_MIC_FINITE_RESULT_CANCELLED;
  else if (s->v.execution_expired)
    s->v.result = ASR_MIC_FINITE_RESULT_TIMEOUT;
  else if (s->v.record_sealed) {
    s->v.result = ASR_MIC_FINITE_RESULT_SUCCESS;
    s->v.record_published = 1;
    s->v.publication_count = 1;
  } else
    s->v.result = ASR_MIC_FINITE_RESULT_ERROR;
  s->v.phase = ASR_MIC_FINITE_PHASE_TERMINAL;
  s->v.next_deadline_ns = 0;
  return ASR_MIC_FINITE_RC_OK;
}
void asr_mic_finite_session_observe(const struct asr_mic_finite_session *s,
                                    struct asr_mic_finite_view *v) {
  if (s && v)
    *v = s->v;
}
