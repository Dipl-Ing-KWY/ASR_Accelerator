/* SPDX-License-Identifier: GPL-2.0 */
#include "asr_audio_period.h"
#ifdef __KERNEL__
#include <linux/math64.h>
#include <linux/string.h>
#else
#include <string.h>
#endif
#define MAX64 (~(asr_audio_period_u64)0)

static asr_audio_period_u64 last_safe_sequence(asr_audio_period_u32 samples) {
#ifdef __KERNEL__
  return div_u64(MAX64 - samples, samples);
#else
  return (MAX64 - samples) / samples;
#endif
}

static void sat(asr_audio_period_u64 *n) {
  if (*n != MAX64)
    ++*n;
}
static int valid(const struct asr_audio_period_state *s,
                 asr_audio_period_u64 now) {
  return s && s->initialized && now >= s->last_now_ns;
}
static int eqid(const struct asr_audio_period_id *a,
                const struct asr_audio_period_id *b) {
  return a->capture_epoch == b->capture_epoch && a->sequence == b->sequence &&
         a->allocation_generation == b->allocation_generation &&
         a->slot == b->slot;
}
static int eqlease(const struct asr_audio_period_lease_id *a,
                   const struct asr_audio_period_lease_id *b) {
  return a->serial == b->serial && eqid(&a->period, &b->period);
}
static void counts(struct asr_audio_period_state *s) {
  asr_audio_period_u32 i;
  struct asr_audio_period_view *v = &s->v;
  v->available_slots = v->queued_slots = v->device_slots = v->complete_slots =
      v->cpu_owned_slots = 0;
  v->descriptor_refs = v->lease_refs = v->reusable_slots = 0;
  for (i = 0; i < s->cfg.slot_count; i++) {
    struct asr_audio_period_slot_view *q = &s->slots[i].v;
    switch (q->state) {
    case ASR_AUDIO_PERIOD_SLOT_AVAILABLE:
      v->available_slots++;
      break;
    case ASR_AUDIO_PERIOD_SLOT_QUEUED:
      v->queued_slots++;
      break;
    case ASR_AUDIO_PERIOD_SLOT_DEVICE:
      v->device_slots++;
      break;
    case ASR_AUDIO_PERIOD_SLOT_COMPLETE:
      v->complete_slots++;
      break;
    case ASR_AUDIO_PERIOD_SLOT_CPU_OWNED:
      v->cpu_owned_slots++;
      break;
    }
    v->descriptor_refs += !!q->descriptor_ref;
    v->lease_refs += !!q->lease_active;
    q->reusable = q->state == ASR_AUDIO_PERIOD_SLOT_AVAILABLE &&
                  !q->descriptor_ref && !v->closing &&
                  v->phase != ASR_AUDIO_PERIOD_PHASE_RECOVERING &&
                  v->phase != ASR_AUDIO_PERIOD_PHASE_OFFLINE &&
                  v->phase != ASR_AUDIO_PERIOD_PHASE_CLOSED;
    v->reusable_slots += q->reusable;
  }
  v->release_allowed = v->stop_proofs == ASR_AUDIO_PERIOD_PROOF_ALL &&
                       !v->descriptor_refs && !v->lease_refs &&
                       (v->phase == ASR_AUDIO_PERIOD_PHASE_STOPPED ||
                        v->phase == ASR_AUDIO_PERIOD_PHASE_CLOSED ||
                        v->phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE);
}
static void advance(struct asr_audio_period_state *s,
                    asr_audio_period_u64 now) {
  s->last_now_ns = now;
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_RECOVERING &&
      now >= s->v.recovery_deadline_ns) {
    s->v.phase = ASR_AUDIO_PERIOD_PHASE_OFFLINE;
    s->v.reason = ASR_AUDIO_PERIOD_REASON_STOP_TIMEOUT;
    s->v.release_allowed = 0;
  }
  counts(s);
}
static void recover(struct asr_audio_period_state *s,
                    asr_audio_period_u32 reason, asr_audio_period_u32 raw,
                    asr_audio_period_u64 now) {
  asr_audio_period_u32 i;
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_RECOVERING ||
      s->v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE)
    return;
  s->v.epoch_valid = 0;
  s->v.first_reason = reason;
  s->v.reason = reason;
  s->v.raw_status = raw;
  s->v.stop_proofs = 0;
  s->v.release_allowed = 0;
  for (i = 0; i < s->cfg.slot_count; i++)
    s->slots[i].v.completion_valid = 0;
  if (s->cfg.recovery_budget_ns > MAX64 - now) {
    s->v.phase = ASR_AUDIO_PERIOD_PHASE_OFFLINE;
    s->v.reason = ASR_AUDIO_PERIOD_REASON_COUNTER;
  } else {
    s->v.phase = ASR_AUDIO_PERIOD_PHASE_RECOVERING;
    s->v.recovery_deadline_ns = now + s->cfg.recovery_budget_ns;
  }
  counts(s);
}
static enum asr_audio_period_rc find_id(struct asr_audio_period_state *s,
                                        const struct asr_audio_period_id *id,
                                        asr_audio_period_u64 now,
                                        struct asr_audio_period_slot **out) {
  if (!valid(s, now) || !id || !id->capture_epoch ||
      !id->allocation_generation || id->slot >= s->cfg.slot_count)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  if (!eqid(id, &s->slots[id->slot].v.id)) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  *out = &s->slots[id->slot];
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc asr_audio_period_init(
    struct asr_audio_period_state *s, const struct asr_audio_period_cfg *cfg,
    struct asr_audio_period_slot *slots,
    const struct asr_audio_period_slot_config *sc, asr_audio_period_u64 now) {
  asr_audio_period_u32 i, k;
  if (!s || !cfg || !slots || !sc || !cfg->slot_count || !cfg->period_samples ||
      cfg->period_samples > 0x3fffffffU || !cfg->sample_rate_hz ||
      !cfg->valid_bits || cfg->valid_bits > 32 || !cfg->min_ready ||
      cfg->min_ready > cfg->slot_count || !cfg->recovery_budget_ns)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  if (s->initialized)
    return ASR_AUDIO_PERIOD_RC_BUSY;
  for (i = 0; i < cfg->slot_count; i++) {
    if (!sc[i].buffer_handle || !sc[i].allocation_generation ||
        sc[i].capacity_bytes < (asr_audio_period_u64)cfg->period_samples * 4)
      return ASR_AUDIO_PERIOD_RC_INVALID;
    for (k = 0; k < i; k++)
      if (sc[i].buffer_handle == sc[k].buffer_handle)
        return ASR_AUDIO_PERIOD_RC_INVALID;
  }
  memset(s, 0, sizeof(*s));
  s->cfg = *cfg;
  s->slots = slots;
  s->initialized = 1;
  s->last_now_ns = now;
  s->v.phase = ASR_AUDIO_PERIOD_PHASE_STOPPED;
  s->v.stop_proofs = ASR_AUDIO_PERIOD_PROOF_ALL;
  s->v.release_allowed = 1;
  s->v.slot_count = cfg->slot_count;
  for (i = 0; i < cfg->slot_count; i++) {
    memset(&slots[i], 0, sizeof(slots[i]));
    slots[i].v.id.slot = i;
    slots[i].v.buffer_handle = sc[i].buffer_handle;
    slots[i].v.id.allocation_generation = sc[i].allocation_generation;
    slots[i].v.capacity_bytes = sc[i].capacity_bytes;
  }
  counts(s);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc
asr_audio_period_begin_epoch(struct asr_audio_period_state *s,
                             asr_audio_period_u64 epoch,
                             asr_audio_period_u64 now) {
  if (!valid(s, now) || !epoch)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  if (epoch <= s->v.capture_epoch) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE)
    return ASR_AUDIO_PERIOD_RC_OFFLINE;
  if (s->v.closing)
    return ASR_AUDIO_PERIOD_RC_CLOSED;
  if (s->v.phase != ASR_AUDIO_PERIOD_PHASE_STOPPED) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  counts(s);
  if (s->v.reusable_slots < s->cfg.min_ready) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  s->v.capture_epoch = epoch;
  s->v.next_sequence = 0;
  s->v.expected_sequence = 0;
  s->v.epoch_valid = 1;
  s->v.phase = ASR_AUDIO_PERIOD_PHASE_PREPARING;
  s->v.stop_proofs = 0;
  s->v.release_allowed = 0;
  s->v.reason = 0;
  s->v.first_reason = 0;
  s->v.raw_status = 0;
  s->v.recovery_deadline_ns = 0;
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc
asr_audio_period_queue(struct asr_audio_period_state *s,
                       asr_audio_period_u32 index, asr_audio_period_u64 now,
                       struct asr_audio_period_id *out) {
  struct asr_audio_period_slot *q;
  if (!valid(s, now) || !out || index >= s->cfg.slot_count)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  advance(s, now);
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE)
    return ASR_AUDIO_PERIOD_RC_OFFLINE;
  if (s->v.closing || s->v.phase == ASR_AUDIO_PERIOD_PHASE_CLOSED)
    return ASR_AUDIO_PERIOD_RC_CLOSED;
  if (s->v.phase != ASR_AUDIO_PERIOD_PHASE_PREPARING &&
      s->v.phase != ASR_AUDIO_PERIOD_PHASE_RUNNING) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  q = &s->slots[index];
  if (q->v.state != ASR_AUDIO_PERIOD_SLOT_AVAILABLE || q->v.descriptor_ref) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  if (s->v.next_sequence == MAX64 ||
      s->v.next_sequence > last_safe_sequence(s->cfg.period_samples)) {
    recover(s, ASR_AUDIO_PERIOD_REASON_COUNTER, 0, now);
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_EXHAUSTED;
  }
  q->v.id.capture_epoch = s->v.capture_epoch;
  q->v.id.sequence = s->v.next_sequence++;
  q->v.cookie = 0;
  q->v.actual_bytes = 0;
  q->v.descriptor_ref = 1;
  q->v.completion_seen = 0;
  q->v.completion_valid = 0;
  q->v.lease_active = 0;
  q->v.lease_id = 0;
  q->v.state = ASR_AUDIO_PERIOD_SLOT_QUEUED;
  *out = q->v.id;
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc asr_audio_period_bind_cookie(
    struct asr_audio_period_state *s, const struct asr_audio_period_id *id,
    asr_audio_period_u64 cookie, asr_audio_period_u64 now) {
  struct asr_audio_period_slot *q;
  enum asr_audio_period_rc r;
  if (!cookie)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  r = find_id(s, id, now, &q);
  if (r)
    return r;
  if (!s->v.epoch_valid || id->capture_epoch != s->v.capture_epoch) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  if (q->v.cookie) {
    if (q->v.cookie == cookie) {
      sat(&s->v.duplicates);
      advance(s, now);
      return ASR_AUDIO_PERIOD_RC_DUPLICATE;
    }
    sat(&s->v.conflicts);
    recover(s, ASR_AUDIO_PERIOD_REASON_CONFLICT, 0, now);
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_CONFLICT;
  }
  if (q->v.state != ASR_AUDIO_PERIOD_SLOT_QUEUED) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  q->v.cookie = cookie;
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc
asr_audio_period_device(struct asr_audio_period_state *s,
                        const struct asr_audio_period_id *id,
                        asr_audio_period_u64 now) {
  struct asr_audio_period_slot *q;
  enum asr_audio_period_rc r = find_id(s, id, now, &q);
  if (r)
    return r;
  if (id->capture_epoch != s->v.capture_epoch ||
      (!s->v.epoch_valid && s->v.phase == ASR_AUDIO_PERIOD_PHASE_STOPPED)) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  advance(s, now);
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE)
    return ASR_AUDIO_PERIOD_RC_OFFLINE;
  if (s->v.closing || s->v.phase == ASR_AUDIO_PERIOD_PHASE_CLOSED)
    return ASR_AUDIO_PERIOD_RC_CLOSED;
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_RECOVERING)
    return ASR_AUDIO_PERIOD_RC_BUSY;
  if (!s->v.epoch_valid) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  if (q->v.state == ASR_AUDIO_PERIOD_SLOT_DEVICE) {
    sat(&s->v.duplicates);
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_DUPLICATE;
  }
  if (q->v.state != ASR_AUDIO_PERIOD_SLOT_QUEUED || !q->v.cookie ||
      (s->v.phase != ASR_AUDIO_PERIOD_PHASE_PREPARING &&
       s->v.phase != ASR_AUDIO_PERIOD_PHASE_RUNNING)) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  q->v.state = ASR_AUDIO_PERIOD_SLOT_DEVICE;
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc asr_audio_period_run(struct asr_audio_period_state *s,
                                              asr_audio_period_u64 epoch,
                                              asr_audio_period_u32 ready,
                                              asr_audio_period_u64 now) {
  if (!valid(s, now) || !epoch || (ready & ~ASR_AUDIO_PERIOD_READY_ALL))
    return ASR_AUDIO_PERIOD_RC_INVALID;
  if (epoch != s->v.capture_epoch) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  advance(s, now);
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE)
    return ASR_AUDIO_PERIOD_RC_OFFLINE;
  if (s->v.closing || s->v.phase == ASR_AUDIO_PERIOD_PHASE_CLOSED)
    return ASR_AUDIO_PERIOD_RC_CLOSED;
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_RUNNING &&
      ready == ASR_AUDIO_PERIOD_READY_ALL) {
    sat(&s->v.duplicates);
    return ASR_AUDIO_PERIOD_RC_DUPLICATE;
  }
  if (s->v.phase != ASR_AUDIO_PERIOD_PHASE_PREPARING ||
      ready != ASR_AUDIO_PERIOD_READY_ALL ||
      s->v.device_slots < s->cfg.min_ready) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  s->v.phase = ASR_AUDIO_PERIOD_PHASE_RUNNING;
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc
asr_audio_period_complete(struct asr_audio_period_state *s,
                          const struct asr_audio_period_event *e,
                          asr_audio_period_u64 now) {
  struct asr_audio_period_slot *q;
  enum asr_audio_period_rc r;
  if (!e || e->outcome > ASR_AUDIO_PERIOD_EVENT_ABORTED || !e->cookie ||
      (e->outcome != ASR_AUDIO_PERIOD_EVENT_OK && e->actual_bytes))
    return ASR_AUDIO_PERIOD_RC_INVALID;
  r = find_id(s, &e->id, now, &q);
  if (r)
    return r;
  if (!s->v.epoch_valid || e->id.capture_epoch != s->v.capture_epoch ||
      q->v.cookie != e->cookie) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  if (q->v.completion_seen) {
    if (q->completion_outcome == e->outcome &&
        q->v.actual_bytes == e->actual_bytes) {
      sat(&s->v.duplicates);
      advance(s, now);
      return ASR_AUDIO_PERIOD_RC_DUPLICATE;
    }
    sat(&s->v.conflicts);
    recover(s, ASR_AUDIO_PERIOD_REASON_CONFLICT, e->raw_status, now);
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_CONFLICT;
  }
  if (q->v.state != ASR_AUDIO_PERIOD_SLOT_DEVICE ||
      s->v.phase != ASR_AUDIO_PERIOD_PHASE_RUNNING) {
    sat(&s->v.conflicts);
    recover(s, ASR_AUDIO_PERIOD_REASON_PROTOCOL, e->raw_status, now);
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_CONFLICT;
  }
  q->v.completion_seen = 1;
  q->completion_outcome = e->outcome;
  q->v.actual_bytes = e->actual_bytes;
  if (e->outcome == ASR_AUDIO_PERIOD_EVENT_ERROR)
    recover(s, ASR_AUDIO_PERIOD_REASON_DMA, e->raw_status, now);
  else if (e->outcome == ASR_AUDIO_PERIOD_EVENT_ABORTED)
    recover(s, ASR_AUDIO_PERIOD_REASON_PROTOCOL, e->raw_status, now);
  else if (e->actual_bytes != (asr_audio_period_u64)s->cfg.period_samples * 4)
    recover(s, ASR_AUDIO_PERIOD_REASON_LENGTH, e->raw_status, now);
  else {
    q->v.state = ASR_AUDIO_PERIOD_SLOT_COMPLETE;
    q->v.completion_valid = 1;
  }
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc
asr_audio_period_acquire(struct asr_audio_period_state *s,
                         asr_audio_period_u64 now,
                         struct asr_audio_period_lease *out) {
  struct asr_audio_period_lease lease;
  asr_audio_period_u32 i;
  if (!valid(s, now) || !out)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  advance(s, now);
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE)
    return ASR_AUDIO_PERIOD_RC_OFFLINE;
  if (s->v.closing || s->v.phase == ASR_AUDIO_PERIOD_PHASE_CLOSED)
    return ASR_AUDIO_PERIOD_RC_CLOSED;
  if (s->v.phase != ASR_AUDIO_PERIOD_PHASE_RUNNING || !s->v.epoch_valid) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  for (i = 0; i < s->cfg.slot_count; i++) {
    struct asr_audio_period_slot *q = &s->slots[i];
    if (q->v.state != ASR_AUDIO_PERIOD_SLOT_COMPLETE ||
        !q->v.completion_valid || q->v.id.sequence != s->v.expected_sequence)
      continue;
    if (s->next_lease_serial == MAX64 ||
        s->v.expected_sequence > last_safe_sequence(s->cfg.period_samples)) {
      recover(s, ASR_AUDIO_PERIOD_REASON_COUNTER, 0, now);
      advance(s, now);
      return ASR_AUDIO_PERIOD_RC_EXHAUSTED;
    }
    memset(&lease, 0, sizeof(lease));
    lease.key.period = q->v.id;
    lease.key.serial = ++s->next_lease_serial;
    lease.buffer_handle = q->v.buffer_handle;
    lease.length_bytes = q->v.actual_bytes;
    lease.first_sample_index =
        s->v.expected_sequence * (asr_audio_period_u64)s->cfg.period_samples;
    lease.sample_count = s->cfg.period_samples;
    lease.sample_rate_hz = s->cfg.sample_rate_hz;
    lease.valid_bits = s->cfg.valid_bits;
    q->v.lease_id = lease.key.serial;
    q->v.lease_active = 1;
    q->v.state = ASR_AUDIO_PERIOD_SLOT_CPU_OWNED;
    s->v.expected_sequence++;
    sat(&s->v.published_periods);
    *out = lease;
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_OK;
  }
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_EMPTY;
}
enum asr_audio_period_rc
asr_audio_period_release(struct asr_audio_period_state *s,
                         const struct asr_audio_period_lease_id *id,
                         asr_audio_period_u64 now) {
  struct asr_audio_period_slot *q;
  if (!valid(s, now) || !id || !id->serial || !id->period.capture_epoch ||
      !id->period.allocation_generation || id->period.slot >= s->cfg.slot_count)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  q = &s->slots[id->period.slot];
  if (!eqid(&id->period, &q->v.id)) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  if (!q->v.lease_active) {
    if (eqlease(id, &q->last_released)) {
      sat(&s->v.duplicates);
      advance(s, now);
      return ASR_AUDIO_PERIOD_RC_DUPLICATE;
    }
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  if (q->v.lease_id != id->serial) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  q->last_released = *id;
  q->v.lease_active = 0;
  q->v.state = ASR_AUDIO_PERIOD_SLOT_AVAILABLE;
  sat(&s->v.released_leases);
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc
asr_audio_period_retire_descriptor(struct asr_audio_period_state *s,
                                   const struct asr_audio_period_id *id,
                                   asr_audio_period_u64 now) {
  struct asr_audio_period_slot *q;
  enum asr_audio_period_rc r = find_id(s, id, now, &q);
  if (r)
    return r;
  if (!q->v.descriptor_ref) {
    sat(&s->v.duplicates);
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_DUPLICATE;
  }
  if (!q->v.completion_seen ||
      q->completion_outcome != ASR_AUDIO_PERIOD_EVENT_OK ||
      q->v.actual_bytes != (asr_audio_period_u64)s->cfg.period_samples * 4) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  q->v.descriptor_ref = 0;
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc asr_audio_period_invalidate(
    struct asr_audio_period_state *s, asr_audio_period_u64 epoch,
    asr_audio_period_u32 reason, asr_audio_period_u32 raw,
    asr_audio_period_u64 now) {
  if (!valid(s, now) || !epoch || reason < ASR_AUDIO_PERIOD_REASON_STOP ||
      reason > ASR_AUDIO_PERIOD_REASON_COUNTER)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  if (epoch != s->v.capture_epoch) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_RECOVERING ||
      s->v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE) {
    sat(&s->v.duplicates);
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_DUPLICATE;
  }
  if (s->v.phase != ASR_AUDIO_PERIOD_PHASE_PREPARING &&
      s->v.phase != ASR_AUDIO_PERIOD_PHASE_RUNNING) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  recover(s, reason, raw, now);
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc
asr_audio_period_close(struct asr_audio_period_state *s,
                       asr_audio_period_u64 now) {
  if (!valid(s, now))
    return ASR_AUDIO_PERIOD_RC_INVALID;
  if (s->v.closing) {
    sat(&s->v.duplicates);
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_DUPLICATE;
  }
  s->v.closing = 1;
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_PREPARING ||
      s->v.phase == ASR_AUDIO_PERIOD_PHASE_RUNNING)
    recover(s, ASR_AUDIO_PERIOD_REASON_CLOSE, 0, now);
  else if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_STOPPED)
    s->v.phase = ASR_AUDIO_PERIOD_PHASE_CLOSED;
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc asr_audio_period_tick(struct asr_audio_period_state *s,
                                               asr_audio_period_u64 now) {
  if (!valid(s, now))
    return ASR_AUDIO_PERIOD_RC_INVALID;
  advance(s, now);
  return ASR_AUDIO_PERIOD_RC_OK;
}
enum asr_audio_period_rc asr_audio_period_stop_proof(
    struct asr_audio_period_state *s, asr_audio_period_u64 epoch,
    asr_audio_period_u32 mask, asr_audio_period_u64 now) {
  asr_audio_period_u32 i;
  if (!valid(s, now) || !epoch || (mask & ~ASR_AUDIO_PERIOD_PROOF_ALL))
    return ASR_AUDIO_PERIOD_RC_INVALID;
  if (epoch != s->v.capture_epoch) {
    sat(&s->v.stale_events);
    return ASR_AUDIO_PERIOD_RC_STALE;
  }
  if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_STOPPED ||
      s->v.phase == ASR_AUDIO_PERIOD_PHASE_CLOSED) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_OK;
  }
  if (s->v.phase != ASR_AUDIO_PERIOD_PHASE_RECOVERING &&
      s->v.phase != ASR_AUDIO_PERIOD_PHASE_OFFLINE) {
    advance(s, now);
    return ASR_AUDIO_PERIOD_RC_BUSY;
  }
  advance(s, now);
  s->v.stop_proofs |= mask;
  if (s->v.stop_proofs == ASR_AUDIO_PERIOD_PROOF_ALL) {
    for (i = 0; i < s->cfg.slot_count; i++) {
      struct asr_audio_period_slot_view *q = &s->slots[i].v;
      q->descriptor_ref = 0;
      q->completion_valid = 0;
      if (q->state != ASR_AUDIO_PERIOD_SLOT_CPU_OWNED)
        q->state = ASR_AUDIO_PERIOD_SLOT_AVAILABLE;
    }
    s->v.release_allowed = 1;
    if (s->v.phase == ASR_AUDIO_PERIOD_PHASE_RECOVERING)
      s->v.phase = s->v.closing ? ASR_AUDIO_PERIOD_PHASE_CLOSED
                                : ASR_AUDIO_PERIOD_PHASE_STOPPED;
  }
  counts(s);
  return ASR_AUDIO_PERIOD_RC_OK;
}
void asr_audio_period_observe(const struct asr_audio_period_state *s,
                              struct asr_audio_period_view *out) {
  if (s && s->initialized && out)
    *out = s->v;
}
enum asr_audio_period_rc
asr_audio_period_observe_slot(const struct asr_audio_period_state *s,
                              asr_audio_period_u32 slot,
                              struct asr_audio_period_slot_view *out) {
  if (!s || !s->initialized || !out || slot >= s->cfg.slot_count)
    return ASR_AUDIO_PERIOD_RC_INVALID;
  *out = s->slots[slot].v;
  return ASR_AUDIO_PERIOD_RC_OK;
}
