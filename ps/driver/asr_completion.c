/* SPDX-License-Identifier: GPL-2.0 */
#include "asr_completion.h"
#ifdef __KERNEL__
#include <linux/string.h>
#else
#include <string.h>
#endif

#define U64_MAX_VALUE (~(asr_completion_u64)0)
#define EVENT_MASK_ALL 7u

static void increment_saturated(asr_completion_u64 *counter) {
  if (*counter != U64_MAX_VALUE)
    ++*counter;
}

static int same_job(const struct asr_completion_job_id *a,
                    const struct asr_completion_job_id *b) {
  return a->epoch == b->epoch && a->job_seq == b->job_seq;
}
static int same_work(const struct asr_completion_work_id *a,
                     const struct asr_completion_work_id *b) {
  return same_job(&a->job, &b->job) && a->work_seq == b->work_seq &&
         a->host_tag == b->host_tag;
}
static int add_checked(asr_completion_u64 a, asr_completion_u64 b,
                       asr_completion_u64 *out) {
  if (b > U64_MAX_VALUE - a)
    return 0;
  *out = a + b;
  return 1;
}
static void deadlines(struct asr_completion_state *s) {
  struct asr_completion_view *v = &s->view;
  if (v->phase == ASR_COMPLETION_PHASE_FINISHED)
    v->next_deadline_ns = 0;
  else if (v->phase == ASR_COMPLETION_PHASE_RECOVERING)
    v->next_deadline_ns = v->recovery_deadline_ns;
  else if ((v->phase == ASR_COMPLETION_PHASE_ACTIVE ||
            v->phase == ASR_COMPLETION_PHASE_COPYING) &&
           v->work_deadline_ns < v->job_deadline_ns)
    v->next_deadline_ns = v->work_deadline_ns;
  else
    v->next_deadline_ns = v->job_deadline_ns;
}
static void first_error(struct asr_completion_state *s,
                        asr_completion_u32 reason, asr_completion_u32 raw,
                        asr_completion_u32 source) {
  if (!s->view.first_error_reason) {
    s->view.first_error_reason = reason;
    s->view.first_error_raw = raw;
    s->view.first_error_source = source;
  }
}
static void recover(struct asr_completion_state *s, asr_completion_u32 trigger,
                    asr_completion_u64 now) {
  struct asr_completion_view *v = &s->view;
  asr_completion_u64 deadline;
  if (v->phase == ASR_COMPLETION_PHASE_RECOVERING ||
      v->phase == ASR_COMPLETION_PHASE_FINISHED)
    return;
  v->first_recovery_trigger = trigger;
  v->phase = ASR_COMPLETION_PHASE_RECOVERING;
  v->output_valid = 0;
  v->output_consumable = 0;
  v->buffers_reusable = 0;
  v->release_allowed = 0;
  if (!add_checked(now, s->recovery_budget_ns, &deadline)) {
    v->phase = ASR_COMPLETION_PHASE_FINISHED;
    v->result = ASR_COMPLETION_RESULT_OFFLINE;
    v->reason = ASR_COMPLETION_REASON_TIME_OVERFLOW;
    v->device_offline = 1;
    v->publication_count++;
  } else
    v->recovery_deadline_ns = deadline;
}
static void adjudicate(struct asr_completion_state *s, asr_completion_u64 now) {
  struct asr_completion_view *v = &s->view;
  if (v->phase == ASR_COMPLETION_PHASE_FINISHED) {
    deadlines(s);
    return;
  }
  if (v->phase == ASR_COMPLETION_PHASE_RECOVERING) {
    if (now >= v->recovery_deadline_ns) {
      v->phase = ASR_COMPLETION_PHASE_FINISHED;
      v->result = ASR_COMPLETION_RESULT_OFFLINE;
      v->reason = ASR_COMPLETION_REASON_STOP_TIMEOUT;
      v->device_offline = 1;
      v->publication_count++;
    }
  } else if (v->first_error_reason)
    recover(s, v->first_error_reason, now);
  else if (v->cancel_requested)
    recover(s,
            v->owner_closed ? ASR_COMPLETION_REASON_CLOSE
                            : ASR_COMPLETION_REASON_CANCEL,
            now);
  else if (now >= v->job_deadline_ns ||
           ((v->phase == ASR_COMPLETION_PHASE_ACTIVE ||
             v->phase == ASR_COMPLETION_PHASE_COPYING) &&
            now >= v->work_deadline_ns))
    recover(s, ASR_COMPLETION_REASON_DEADLINE, now);
  deadlines(s);
}
static int valid_now(const struct asr_completion_state *s,
                     asr_completion_u64 now) {
  return s && s->initialized && now >= s->last_now_ns;
}
static void update_now(struct asr_completion_state *s, asr_completion_u64 now) {
  s->last_now_ns = now;
}
static enum asr_completion_rc job_check(struct asr_completion_state *s,
                                        const struct asr_completion_job_id *id,
                                        asr_completion_u64 now) {
  if (!s || !s->initialized || !id)
    return ASR_COMPLETION_RC_INVALID;
  if (now < s->last_now_ns)
    return ASR_COMPLETION_RC_INVALID;
  if (!same_job(&s->view.id, id)) {
    increment_saturated(&s->view.stale_events);
    return ASR_COMPLETION_RC_STALE;
  }
  return ASR_COMPLETION_RC_OK;
}
static enum asr_completion_rc
work_check(struct asr_completion_state *s,
           const struct asr_completion_work_id *id, asr_completion_u64 now) {
  if (!s || !s->initialized || !id)
    return ASR_COMPLETION_RC_INVALID;
  if (now < s->last_now_ns)
    return ASR_COMPLETION_RC_INVALID;
  if (!s->has_work ||
      (s->work_retired && s->view.phase != ASR_COMPLETION_PHASE_FINISHED) ||
      !same_work(&s->work.id, id)) {
    increment_saturated(&s->view.stale_events);
    return ASR_COMPLETION_RC_STALE;
  }
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc asr_completion_init(struct asr_completion_state *s,
                                           const struct asr_completion_cfg *cfg,
                                           asr_completion_u64 now) {
  asr_completion_u64 deadline;
  if (!s || !cfg || !cfg->id.epoch || !cfg->id.job_seq || !cfg->work_count ||
      !cfg->job_budget_ns || !cfg->recovery_budget_ns ||
      !add_checked(now, cfg->job_budget_ns, &deadline))
    return ASR_COMPLETION_RC_INVALID;
  if (s->initialized)
    return ASR_COMPLETION_RC_BUSY;
  memset(s, 0, sizeof(*s));
  s->view.id = cfg->id;
  s->view.work_count = cfg->work_count;
  s->view.phase = ASR_COMPLETION_PHASE_READY;
  s->view.job_deadline_ns = deadline;
  s->recovery_budget_ns = cfg->recovery_budget_ns;
  s->last_now_ns = now;
  s->initialized = 1;
  deadlines(s);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc
asr_completion_begin_work(struct asr_completion_state *s,
                          const struct asr_completion_work *w,
                          asr_completion_u64 now) {
  asr_completion_u64 deadline;
  enum asr_completion_rc rc;
  if (!w || !w->work_budget_ns || !w->expect_in_bytes || !w->expect_out_bytes ||
      w->expect_in_bytes > 0xffffffffULL ||
      w->expect_out_bytes > 0xffffffffULL || !w->id.host_tag)
    return ASR_COMPLETION_RC_INVALID;
  rc = job_check(s, &w->id.job, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if (!add_checked(now, w->work_budget_ns, &deadline))
    return ASR_COMPLETION_RC_INVALID;
  if (w->id.work_seq != s->view.completed_works ||
      w->id.work_seq >= s->view.work_count)
    return ASR_COMPLETION_RC_INVALID;
  if (s->has_work && w->id.host_tag <= s->work.id.host_tag)
    return ASR_COMPLETION_RC_INVALID;
  if (s->view.phase != ASR_COMPLETION_PHASE_READY &&
      s->view.phase != ASR_COMPLETION_PHASE_BETWEEN)
    return ASR_COMPLETION_RC_BUSY;
  update_now(s, now);
  adjudicate(s, now);
  if (s->view.phase == ASR_COMPLETION_PHASE_RECOVERING ||
      s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_BUSY;
  s->work = *w;
  s->has_work = 1;
  s->work_retired = 0;
  memset(s->events, 0, sizeof(s->events));
  memset(s->cookies, 0, sizeof(s->cookies));
  s->view.current_work_seq = w->id.work_seq;
  s->view.work_deadline_ns =
      deadline < s->view.job_deadline_ns ? deadline : s->view.job_deadline_ns;
  s->view.received_mask = 0;
  s->view.cookie_bound_mask = 0;
  s->event_seen_mask = 0;
  s->proof_bits = 0;
  s->view.phase = ASR_COMPLETION_PHASE_ACTIVE;
  deadlines(s);
  return ASR_COMPLETION_RC_OK;
}

enum asr_completion_rc
asr_completion_bind_cookie(struct asr_completion_state *s,
                           const struct asr_completion_work_id *id,
                           asr_completion_u32 source, asr_completion_u64 cookie,
                           asr_completion_u64 now) {
  enum asr_completion_rc rc;
  asr_completion_u32 bit;
  if ((source != ASR_COMPLETION_SOURCE_TX &&
       source != ASR_COMPLETION_SOURCE_RX) ||
      !cookie)
    return ASR_COMPLETION_RC_INVALID;
  rc = work_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_TERMINAL;
  bit = 1u << (source - 1u);
  if (s->view.cookie_bound_mask & bit) {
    if (s->cookies[source - 1u] != cookie) {
      increment_saturated(&s->view.conflicting_events);
      first_error(s, ASR_COMPLETION_REASON_CONFLICT, 0, source);
      update_now(s, now);
      adjudicate(s, now);
      return ASR_COMPLETION_RC_CONFLICT;
    }
    increment_saturated(&s->view.duplicate_events);
    update_now(s, now);
    adjudicate(s, now);
    return ASR_COMPLETION_RC_DUPLICATE;
  }
  update_now(s, now);
  adjudicate(s, now);
  if (s->view.phase != ASR_COMPLETION_PHASE_ACTIVE)
    return ASR_COMPLETION_RC_BUSY;
  s->cookies[source - 1u] = cookie;
  s->view.cookie_bound_mask |= bit;
  return ASR_COMPLETION_RC_OK;
}

static int event_equal(const struct asr_completion_event *a,
                       const struct asr_completion_event *b) {
  return a->source == b->source && a->outcome == b->outcome &&
         a->cookie == b->cookie && a->in_bytes == b->in_bytes &&
         a->out_bytes == b->out_bytes && a->count_valid == b->count_valid &&
         a->reason == b->reason;
}
enum asr_completion_rc
asr_completion_event(struct asr_completion_state *s,
                     const struct asr_completion_event *e,
                     asr_completion_u64 now) {
  enum asr_completion_rc rc;
  asr_completion_u32 bit, expected_counts;
  if (!e || e->source < ASR_COMPLETION_SOURCE_TX ||
      e->source > ASR_COMPLETION_SOURCE_PL ||
      e->outcome > ASR_COMPLETION_EVENT_ABORTED ||
      (e->count_valid & ~(ASR_COMPLETION_COUNT_IN | ASR_COMPLETION_COUNT_OUT)))
    return ASR_COMPLETION_RC_INVALID;
  if (e->source == ASR_COMPLETION_SOURCE_PL && e->cookie)
    return ASR_COMPLETION_RC_INVALID;
  if (e->outcome == ASR_COMPLETION_EVENT_OK) {
    expected_counts =
        e->source == ASR_COMPLETION_SOURCE_TX
            ? 0u
            : (e->source == ASR_COMPLETION_SOURCE_RX
                   ? ASR_COMPLETION_COUNT_OUT
                   : ASR_COMPLETION_COUNT_IN | ASR_COMPLETION_COUNT_OUT);
    if (e->count_valid != expected_counts ||
        (!(e->count_valid & ASR_COMPLETION_COUNT_IN) && e->in_bytes) ||
        (!(e->count_valid & ASR_COMPLETION_COUNT_OUT) && e->out_bytes) ||
        e->reason)
      return ASR_COMPLETION_RC_INVALID;
  } else if (e->count_valid || e->in_bytes || e->out_bytes ||
             (e->outcome == ASR_COMPLETION_EVENT_ABORTED &&
              e->reason != ASR_COMPLETION_REASON_NONE) ||
             (e->outcome == ASR_COMPLETION_EVENT_ERROR &&
              (e->reason < ASR_COMPLETION_REASON_DMA ||
               e->reason > ASR_COMPLETION_REASON_PROTOCOL))) {
    return ASR_COMPLETION_RC_INVALID;
  }
  rc = work_check(s, &e->id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  bit = 1u << (e->source - 1u);
  if (e->source != ASR_COMPLETION_SOURCE_PL &&
      (!(s->view.cookie_bound_mask & bit) ||
       e->cookie != s->cookies[e->source - 1u])) {
    increment_saturated(&s->view.stale_events);
    return ASR_COMPLETION_RC_STALE;
  }
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED) {
    increment_saturated(&s->view.late_events);
    return ASR_COMPLETION_RC_TERMINAL;
  }
  if (e->outcome == ASR_COMPLETION_EVENT_ABORTED) {
    if (s->view.phase != ASR_COMPLETION_PHASE_RECOVERING)
      first_error(s, ASR_COMPLETION_REASON_PROTOCOL, e->raw_status, e->source);
    update_now(s, now);
    adjudicate(s, now);
    return ASR_COMPLETION_RC_OK;
  }
  if (s->event_seen_mask & bit) {
    if (event_equal(&s->events[e->source - 1u], e)) {
      increment_saturated(&s->view.duplicate_events);
      update_now(s, now);
      adjudicate(s, now);
      return ASR_COMPLETION_RC_DUPLICATE;
    }
    increment_saturated(&s->view.conflicting_events);
    first_error(s, ASR_COMPLETION_REASON_CONFLICT, e->raw_status, e->source);
    update_now(s, now);
    adjudicate(s, now);
    return ASR_COMPLETION_RC_CONFLICT;
  }
  s->events[e->source - 1u] = *e;
  s->event_seen_mask |= bit;
  if (e->outcome != ASR_COMPLETION_EVENT_OK)
    first_error(s, e->reason, e->raw_status, e->source);
  else if (((e->count_valid & ASR_COMPLETION_COUNT_IN) &&
            e->in_bytes != s->work.expect_in_bytes) ||
           ((e->count_valid & ASR_COMPLETION_COUNT_OUT) &&
            e->out_bytes != s->work.expect_out_bytes))
    first_error(s, ASR_COMPLETION_REASON_LENGTH, e->raw_status, e->source);
  else if (s->view.phase == ASR_COMPLETION_PHASE_ACTIVE ||
           s->view.phase == ASR_COMPLETION_PHASE_COPYING)
    s->view.received_mask |= bit;
  update_now(s, now);
  adjudicate(s, now);
  return ASR_COMPLETION_RC_OK;
}

enum asr_completion_rc
asr_completion_cancel(struct asr_completion_state *s,
                      const struct asr_completion_job_id *id,
                      asr_completion_u64 now) {
  enum asr_completion_rc rc = job_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_TERMINAL;
  s->view.cancel_requested = 1;
  update_now(s, now);
  adjudicate(s, now);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc
asr_completion_close(struct asr_completion_state *s,
                     const struct asr_completion_job_id *id,
                     asr_completion_u64 now) {
  enum asr_completion_rc rc = job_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  s->view.owner_closed = 1;
  s->view.output_consumable = 0;
  update_now(s, now);
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_TERMINAL;
  s->view.cancel_requested = 1;
  adjudicate(s, now);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc asr_completion_fail(
    struct asr_completion_state *s, const struct asr_completion_job_id *id,
    asr_completion_u32 reason, asr_completion_u32 raw, asr_completion_u64 now) {
  enum asr_completion_rc rc;
  if (reason < ASR_COMPLETION_REASON_DMA ||
      reason > ASR_COMPLETION_REASON_PROTOCOL)
    return ASR_COMPLETION_RC_INVALID;
  rc = job_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED) {
    increment_saturated(&s->view.late_events);
    return ASR_COMPLETION_RC_TERMINAL;
  }
  first_error(s, reason, raw, 0);
  update_now(s, now);
  adjudicate(s, now);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc asr_completion_tick(struct asr_completion_state *s,
                                           asr_completion_u64 now) {
  if (!valid_now(s, now))
    return ASR_COMPLETION_RC_INVALID;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_TERMINAL;
  update_now(s, now);
  adjudicate(s, now);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc
asr_completion_claim_copy(struct asr_completion_state *s,
                          const struct asr_completion_work_id *id,
                          asr_completion_u64 now) {
  enum asr_completion_rc rc = work_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_TERMINAL;
  update_now(s, now);
  adjudicate(s, now);
  if (s->view.phase != ASR_COMPLETION_PHASE_ACTIVE ||
      s->view.received_mask != EVENT_MASK_ALL)
    return ASR_COMPLETION_RC_BUSY;
  s->view.phase = ASR_COMPLETION_PHASE_COPYING;
  s->view.copy_inflight = 1;
  deadlines(s);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc
asr_completion_copy_done(struct asr_completion_state *s,
                         const struct asr_completion_work_id *id,
                         asr_completion_u32 outcome, asr_completion_u64 now) {
  enum asr_completion_rc rc;
  if (outcome > ASR_COMPLETION_COPY_SKIPPED)
    return ASR_COMPLETION_RC_INVALID;
  rc = work_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if (s->view.phase == ASR_COMPLETION_PHASE_COPIED) {
    if (outcome == ASR_COMPLETION_COPY_OK) {
      increment_saturated(&s->view.duplicate_events);
      update_now(s, now);
      adjudicate(s, now);
      return ASR_COMPLETION_RC_DUPLICATE;
    }
    increment_saturated(&s->view.conflicting_events);
    first_error(s, ASR_COMPLETION_REASON_CONFLICT, 0, 0);
    update_now(s, now);
    adjudicate(s, now);
    return ASR_COMPLETION_RC_CONFLICT;
  }
  if (!s->view.copy_inflight)
    return s->view.phase == ASR_COMPLETION_PHASE_FINISHED
               ? ASR_COMPLETION_RC_TERMINAL
               : ASR_COMPLETION_RC_BUSY;
  if (outcome == ASR_COMPLETION_COPY_SKIPPED &&
      s->view.phase != ASR_COMPLETION_PHASE_RECOVERING &&
      s->view.phase != ASR_COMPLETION_PHASE_FINISHED &&
      now < s->view.job_deadline_ns && now < s->view.work_deadline_ns &&
      !s->view.cancel_requested && !s->view.first_error_reason)
    return ASR_COMPLETION_RC_INVALID;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED) {
    s->view.copy_inflight = 0;
    increment_saturated(&s->view.late_events);
    update_now(s, now);
    return ASR_COMPLETION_RC_OK;
  }
  if (outcome == ASR_COMPLETION_COPY_FAILED)
    first_error(s, ASR_COMPLETION_REASON_COPY, 0, 0);
  update_now(s, now);
  adjudicate(s, now);
  s->view.copy_inflight = 0;
  if (s->view.phase == ASR_COMPLETION_PHASE_COPYING &&
      outcome == ASR_COMPLETION_COPY_OK)
    s->view.phase = ASR_COMPLETION_PHASE_COPIED;
  deadlines(s);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc asr_completion_retire_work(
    struct asr_completion_state *s, const struct asr_completion_work_id *id,
    asr_completion_u32 proof_bits, asr_completion_u64 now) {
  enum asr_completion_rc rc;
  if (proof_bits & ~ASR_COMPLETION_PROOF_ALL)
    return ASR_COMPLETION_RC_INVALID;
  if (s && s->initialized && id && now >= s->last_now_ns && s->has_work &&
      s->work_retired && same_work(&s->work.id, id) &&
      (s->view.phase == ASR_COMPLETION_PHASE_BETWEEN ||
       s->view.phase == ASR_COMPLETION_PHASE_PUBLISH_READY)) {
    increment_saturated(&s->view.duplicate_events);
    update_now(s, now);
    adjudicate(s, now);
    return ASR_COMPLETION_RC_DUPLICATE;
  }
  rc = work_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_TERMINAL;
  update_now(s, now);
  adjudicate(s, now);
  if (s->view.phase != ASR_COMPLETION_PHASE_COPIED ||
      proof_bits != ASR_COMPLETION_PROOF_ALL)
    return ASR_COMPLETION_RC_BUSY;
  s->view.completed_works++;
  s->work_retired = 1;
  s->view.phase = s->view.completed_works == s->view.work_count
                      ? ASR_COMPLETION_PHASE_PUBLISH_READY
                      : ASR_COMPLETION_PHASE_BETWEEN;
  deadlines(s);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc
asr_completion_publish_success(struct asr_completion_state *s,
                               const struct asr_completion_job_id *id,
                               asr_completion_u64 now) {
  enum asr_completion_rc rc = job_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_TERMINAL;
  update_now(s, now);
  adjudicate(s, now);
  if (s->view.phase != ASR_COMPLETION_PHASE_PUBLISH_READY)
    return ASR_COMPLETION_RC_BUSY;
  s->view.phase = ASR_COMPLETION_PHASE_FINISHED;
  s->view.result = ASR_COMPLETION_RESULT_SUCCESS;
  s->view.output_valid = 1;
  s->view.output_consumable = !s->view.owner_closed;
  s->view.buffers_reusable = 1;
  s->view.release_allowed = 1;
  s->view.publication_count++;
  deadlines(s);
  return ASR_COMPLETION_RC_OK;
}
enum asr_completion_rc asr_completion_stop_proof(
    struct asr_completion_state *s, const struct asr_completion_job_id *id,
    asr_completion_u32 proof_bits, asr_completion_u64 now) {
  enum asr_completion_rc rc;
  if (proof_bits & ~ASR_COMPLETION_PROOF_ALL)
    return ASR_COMPLETION_RC_INVALID;
  rc = job_check(s, id, now);
  if (rc != ASR_COMPLETION_RC_OK)
    return rc;
  if ((proof_bits & ASR_COMPLETION_PROOF_EXECUTOR_QUIET) &&
      s->view.copy_inflight)
    return ASR_COMPLETION_RC_INVALID;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED &&
      s->view.result != ASR_COMPLETION_RESULT_OFFLINE)
    return ASR_COMPLETION_RC_TERMINAL;
  if (s->view.phase != ASR_COMPLETION_PHASE_RECOVERING &&
      s->view.result != ASR_COMPLETION_RESULT_OFFLINE)
    return ASR_COMPLETION_RC_BUSY;
  update_now(s, now);
  adjudicate(s, now);
  s->proof_bits |= proof_bits;
  if (s->proof_bits == ASR_COMPLETION_PROOF_ALL) {
    s->view.release_allowed = 1;
    if (s->view.phase == ASR_COMPLETION_PHASE_RECOVERING) {
      s->view.phase = ASR_COMPLETION_PHASE_FINISHED;
      s->view.buffers_reusable = 1;
      if (s->view.first_error_reason) {
        s->view.result = ASR_COMPLETION_RESULT_ERROR;
        s->view.reason = s->view.first_error_reason;
      } else if (s->view.cancel_requested) {
        s->view.result = ASR_COMPLETION_RESULT_CANCELLED;
        s->view.reason = s->view.owner_closed ? ASR_COMPLETION_REASON_CLOSE
                                              : ASR_COMPLETION_REASON_CANCEL;
      } else {
        s->view.result = ASR_COMPLETION_RESULT_TIMEOUT;
        s->view.reason = ASR_COMPLETION_REASON_DEADLINE;
      }
      s->view.publication_count++;
    }
  }
  deadlines(s);
  return ASR_COMPLETION_RC_OK;
}
void asr_completion_observe(const struct asr_completion_state *s,
                            struct asr_completion_view *view) {
  if (s && view && s->initialized)
    *view = s->view;
}
enum asr_completion_rc
asr_completion_wait(struct asr_completion_state *s,
                    const struct asr_completion_job_id *id,
                    asr_completion_u64 now, asr_completion_u64 wait_deadline,
                    struct asr_completion_view *view) {
  if (!s || !s->initialized || !id || !view || now < s->last_now_ns)
    return ASR_COMPLETION_RC_INVALID;
  if (!same_job(&s->view.id, id))
    return ASR_COMPLETION_RC_STALE;
  *view = s->view;
  if (s->view.phase == ASR_COMPLETION_PHASE_FINISHED)
    return ASR_COMPLETION_RC_TERMINAL;
  return now >= wait_deadline ? ASR_COMPLETION_RC_WAIT_EXPIRED
                              : ASR_COMPLETION_RC_OK;
}
