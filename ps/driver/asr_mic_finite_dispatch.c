/* SPDX-License-Identifier: GPL-2.0 */
#include "asr_mic_finite_dispatch.h"
#include "asr_mic_finite_board_generated.h"
#ifdef __KERNEL__
#include <linux/string.h>
#else
#include <string.h>
#endif

static int same_id(const struct asr_mic_finite_id *a, const struct asr_mic_finite_id *b) {
    return a->session_id == b->session_id && a->capture_epoch == b->capture_epoch;
}

enum asr_mic_facts_rc asr_mic_finite_dispatch_build_plan(const struct asr_mic_finite_id *id,
                                                         asr_mic_facts_u32 mode,
                                                         struct asr_mic_dispatch_plan *out) {
    asr_mic_facts_u32 n;
    asr_mic_facts_u64 budget;
    if (!out)
        return ASR_MIC_FACTS_RC_INVALID;
    memset(out, 0, sizeof(*out));
    if (!id || !id->session_id || !id->capture_epoch ||
        (mode != ASR_MIC_PS_MODE_SHORT && mode != ASR_MIC_PS_MODE_LONG))
        return ASR_MIC_FACTS_RC_INVALID;
    n = mode == ASR_MIC_PS_MODE_LONG ? ASR_MIC_PS_LONG_PERIODS : ASR_MIC_PS_SHORT_PERIODS;
    budget = mode == ASR_MIC_PS_MODE_LONG ? ASR_MIC_PS_LONG_CAPTURE_BUDGET_NS
                                          : ASR_MIC_PS_SHORT_CAPTURE_BUDGET_NS;
    out->expect.id = *id;
    out->expect.mode = mode;
    out->samples =
        mode == ASR_MIC_PS_MODE_LONG ? ASR_MIC_PS_LONG_SAMPLES : ASR_MIC_PS_SHORT_SAMPLES;
    out->bytes = out->samples * 4u;
    out->session_cfg.id = *id;
    out->session_cfg.period_samples = ASR_MIC_PS_PERIOD_SAMPLES;
    out->session_cfg.period_count = n;
    out->session_cfg.config_budget_ns = ASR_MIC_PS_CONFIG_BUDGET_NS;
    out->session_cfg.arm_budget_ns = ASR_MIC_PS_ARM_BUDGET_NS;
    out->session_cfg.capture_budget_ns = budget;
    out->session_cfg.cleanup_budget_ns = ASR_MIC_PS_CLEANUP_BUDGET_NS;
    out->period_cfg.slot_count = n;
    out->period_cfg.period_samples = ASR_MIC_PS_PERIOD_SAMPLES;
    out->period_cfg.sample_rate_hz = ASR_MIC_PS_SAMPLE_RATE_HZ;
    out->period_cfg.valid_bits = ASR_MIC_PS_VALID_BITS;
    out->period_cfg.min_ready = n;
    out->period_cfg.recovery_budget_ns = ASR_MIC_PS_CLEANUP_BUDGET_NS;
    return ASR_MIC_FACTS_RC_OK;
}

static int valid_plan(const struct asr_mic_dispatch_plan *p) {
    struct asr_mic_dispatch_plan x;
    if (!p || asr_mic_finite_dispatch_build_plan(&p->expect.id, p->expect.mode, &x))
        return 0;
    return same_id(&p->session_cfg.id, &x.session_cfg.id) && p->samples == x.samples &&
           p->bytes == x.bytes && p->session_cfg.period_samples == x.session_cfg.period_samples &&
           p->session_cfg.period_count == x.session_cfg.period_count &&
           p->session_cfg.config_budget_ns == x.session_cfg.config_budget_ns &&
           p->session_cfg.arm_budget_ns == x.session_cfg.arm_budget_ns &&
           p->session_cfg.capture_budget_ns == x.session_cfg.capture_budget_ns &&
           p->session_cfg.cleanup_budget_ns == x.session_cfg.cleanup_budget_ns &&
           p->period_cfg.slot_count == x.period_cfg.slot_count &&
           p->period_cfg.period_samples == x.period_cfg.period_samples &&
           p->period_cfg.sample_rate_hz == x.period_cfg.sample_rate_hz &&
           p->period_cfg.valid_bits == x.period_cfg.valid_bits &&
           p->period_cfg.min_ready == x.period_cfg.min_ready &&
           p->period_cfg.recovery_budget_ns == x.period_cfg.recovery_budget_ns;
}
static int valid_id(const struct asr_mic_finite_id *id) {
    return id->session_id && id->capture_epoch;
}
static int valid_views(const struct asr_mic_finite_view *s, const struct asr_audio_period_view *v) {
    return s->phase <= ASR_MIC_FINITE_PHASE_TERMINAL &&
           s->result <= ASR_MIC_FINITE_RESULT_OFFLINE && s->prepared <= 1 && s->issued <= 1 &&
           s->start_accepted <= 1 && s->capture_ready <= 1 && s->record_sealed <= 1 &&
           s->record_published <= 1 && s->cancel_requested <= 1 && s->execution_expired <= 1 &&
           s->device_offline <= 1 && s->release_allowed <= 1 && s->resources_released <= 1 &&
           v->phase <= ASR_AUDIO_PERIOD_PHASE_CLOSED && v->epoch_valid <= 1 && v->closing <= 1 &&
           v->release_allowed <= 1;
}
static enum asr_mic_facts_rc rejected(struct asr_mic_dispatch_output *o, enum asr_mic_facts_rc rc,
                                      asr_mic_facts_u32 reason) {
    o->decoded.reason = reason;
    return rc;
}

enum asr_mic_facts_rc asr_mic_finite_dispatch_classify_arm(const struct asr_mic_dispatch_plan *p,
                                                           const struct asr_mic_finite_view *s,
                                                           const struct asr_audio_period_view *v,
                                                           const struct asr_mic_finite_ticket *t,
                                                           const struct asr_mic_dispatch_arm *a,
                                                           struct asr_mic_dispatch_output *o) {
    asr_mic_facts_u32 n, required, prestart;
    if (!o)
        return ASR_MIC_FACTS_RC_INVALID;
    memset(o, 0, sizeof(*o));
    if (!valid_plan(p) || !s || !v || !t || !a || !valid_id(&s->id) || !valid_id(&t->id) ||
        !valid_id(&a->id) || !t->serial || t->action != ASR_MIC_FINITE_ACTION_ISSUE ||
        !valid_views(s, v) || a->valid > 1 || a->consumer_ready > 1)
        return ASR_MIC_FACTS_RC_INVALID;
    if (!same_id(&s->id, &p->expect.id) || !same_id(&t->id, &p->expect.id) ||
        !same_id(&a->id, &p->expect.id) || t->serial != s->inflight_serial)
        return ASR_MIC_FACTS_RC_STALE;
    if (s->result != ASR_MIC_FINITE_RESULT_PENDING || s->phase != ASR_MIC_FINITE_PHASE_ARM ||
        s->prepared != 1 || s->issued != 0 || s->inflight_action != ASR_MIC_FINITE_ACTION_ISSUE)
        return ASR_MIC_FACTS_RC_NOT_READY;
    n = p->period_cfg.slot_count;
    if (v->capture_epoch != p->expect.id.capture_epoch || v->slot_count != n)
        return rejected(o, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (v->phase != ASR_AUDIO_PERIOD_PHASE_PREPARING || !v->epoch_valid)
        return ASR_MIC_FACTS_RC_NOT_READY;
    if (v->device_slots != n || v->descriptor_refs != n || v->available_slots || v->queued_slots ||
        v->complete_slots || v->cpu_owned_slots || v->lease_refs || v->next_sequence != n ||
        v->expected_sequence != 0)
        return rejected(o, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (!a->valid)
        return ASR_MIC_FACTS_RC_NOT_READY;
    if (a->source_epoch != p->expect.id.capture_epoch)
        return ASR_MIC_FACTS_RC_STALE;
    o->decoded.raw_error_mask = a->source_error;
    if ((a->source_status & ~ASR_MIC_PS_STATUS_MASK) || (a->source_error & ~ASR_MIC_PS_ERROR_MASK))
        return rejected(o, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (a->source_error) {
        o->decoded.facts.error_mask = a->source_error;
        return rejected(o, ASR_MIC_FACTS_RC_SOURCE_ERROR, ASR_MIC_FINITE_REASON_SOURCE);
    }
    if (a->source_status & ASR_MIC_PS_STATUS_FAULT)
        return rejected(o, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (a->sr & ASR_MIC_PS_DMA_SR_ERRORS)
        return rejected(o, ASR_MIC_FACTS_RC_DMA_ERROR, ASR_MIC_FINITE_REASON_DMA);
    prestart = ASR_MIC_PS_STATUS_RUNNING | ASR_MIC_PS_STATUS_SOURCE_CLOSED |
               ASR_MIC_PS_STATUS_DRAINED | ASR_MIC_PS_STATUS_SOURCE_VALID;
    if (a->source_limit != p->samples || (a->source_status & prestart))
        return rejected(o, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    required = ASR_MIC_PS_STATUS_CODEC_READY | ASR_MIC_PS_STATUS_RESET_READY |
               ASR_MIC_PS_STATUS_CONFIGURED | ASR_MIC_PS_STATUS_CLOCK_VALID;
    if ((a->source_status & required) != required || !a->consumer_ready)
        return ASR_MIC_FACTS_RC_NOT_READY;
    if (!(a->cr & ASR_MIC_PS_DMA_CR_RUN) || (a->cr & ASR_MIC_PS_DMA_CR_RESET) ||
        (a->sr & (ASR_MIC_PS_DMA_SR_HALTED | ASR_MIC_PS_DMA_SR_IDLE | ASR_MIC_PS_DMA_SR_IRQS)) ||
        !(a->sr & ASR_MIC_PS_DMA_SR_SG) ||
        ((a->cr & ASR_MIC_PS_DMA_CR_COALESCE_MASK) >> ASR_MIC_PS_DMA_CR_COALESCE_SHIFT) != n ||
        !a->expected_tail || a->taildesc != a->expected_tail)
        return rejected(o, ASR_MIC_FACTS_RC_UNSAFE, ASR_MIC_FINITE_REASON_DMA);
    o->ready_mask = ASR_AUDIO_PERIOD_READY_ALL;
    o->decoded.facts.flags = ASR_MIC_FINITE_F_DMA_ARMED;
    o->decoded.facts.period = *v;
    return ASR_MIC_FACTS_RC_OK;
}

enum asr_mic_facts_rc asr_mic_finite_dispatch_classify_capture(
    const struct asr_mic_dispatch_plan *p, const struct asr_mic_finite_view *s,
    const struct asr_audio_period_view *v, asr_mic_facts_u32 read_rc,
    const struct asr_mic_csr_snapshot *snap, const struct asr_mic_dispatch_barrier *b,
    struct asr_mic_dispatch_output *o) {
    struct asr_mic_facts_decoded decoded;
    enum asr_mic_facts_rc rc;
    asr_mic_facts_u32 n;
    if (!o)
        return ASR_MIC_FACTS_RC_INVALID;
    memset(o, 0, sizeof(*o));
    if (!valid_plan(p) || !s || !v || !snap || !b || !valid_id(&s->id) || !valid_views(s, v) ||
        (read_rc != ASR_MIC_FACTS_RC_OK && read_rc != ASR_MIC_FACTS_RC_INVALID &&
         read_rc != ASR_MIC_FACTS_RC_IO && read_rc != ASR_MIC_FACTS_RC_NOT_READY &&
         read_rc != ASR_MIC_FACTS_RC_PROTOCOL && read_rc != ASR_MIC_FACTS_RC_SOURCE_ERROR))
        return ASR_MIC_FACTS_RC_INVALID;
    if (!same_id(&s->id, &p->expect.id))
        return ASR_MIC_FACTS_RC_STALE;
    if (s->result != ASR_MIC_FINITE_RESULT_PENDING || s->phase != ASR_MIC_FINITE_PHASE_CAPTURE ||
        s->start_accepted != 1)
        return ASR_MIC_FACTS_RC_NOT_READY;
    n = p->period_cfg.slot_count;
    if (v->capture_epoch != p->expect.id.capture_epoch || v->slot_count != n)
        return rejected(o, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (read_rc == ASR_MIC_FACTS_RC_INVALID || read_rc == ASR_MIC_FACTS_RC_IO)
        return (enum asr_mic_facts_rc)read_rc;
    if (read_rc != ASR_MIC_FACTS_RC_OK) {
        if (snap->valid_mask != 0x0f || snap->anchors_valid != 0x0f || snap->io_error != 0 ||
            snap->io_failed_offset != ~(asr_mic_facts_u32)0)
            return ASR_MIC_FACTS_RC_INVALID;
        if (snap->epoch_before != p->expect.id.capture_epoch)
            return ASR_MIC_FACTS_RC_STALE;
        rc = asr_mic_capture_facts_classify_prefix(snap);
        if (rc != (enum asr_mic_facts_rc)read_rc)
            return ASR_MIC_FACTS_RC_INVALID;
        if (rc == ASR_MIC_FACTS_RC_SOURCE_ERROR) {
            o->decoded.raw_error_mask = snap->error_before;
            o->decoded.facts.error_mask = snap->error_before;
            o->decoded.reason = ASR_MIC_FINITE_REASON_SOURCE;
        } else if (rc == ASR_MIC_FACTS_RC_PROTOCOL) {
            o->decoded.raw_error_mask = snap->error_before;
            o->decoded.reason = ASR_MIC_FINITE_REASON_PROTOCOL;
        }
        return rc;
    }
    rc = asr_mic_capture_facts_decode_final(&p->expect, snap, &decoded);
    if (rc != ASR_MIC_FACTS_RC_OK) {
        o->decoded = decoded;
        return rc;
    }
    if (!valid_id(&b->id) || b->valid > 1 || b->irq_synced > 1 || b->callbacks_synced > 1)
        return ASR_MIC_FACTS_RC_INVALID;
    if (!same_id(&b->id, &p->expect.id))
        return ASR_MIC_FACTS_RC_STALE;
    if (!b->valid || !b->irq_synced || !b->callbacks_synced || b->context_refs)
        return ASR_MIC_FACTS_RC_NOT_READY;
    if (v->phase != ASR_AUDIO_PERIOD_PHASE_RUNNING || !v->epoch_valid)
        return ASR_MIC_FACTS_RC_NOT_READY;
    if (v->cpu_owned_slots || v->lease_refs || v->next_sequence != n || v->expected_sequence)
        return rejected(o, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (v->complete_slots != n || v->available_slots || v->queued_slots || v->device_slots ||
        (v->descriptor_refs && v->descriptor_refs != n))
        return ASR_MIC_FACTS_RC_NOT_READY;
    o->decoded = decoded;
    o->decoded.facts.flags |= ASR_MIC_FINITE_F_CALLBACKS_DRAINED;
    o->decoded.facts.period = *v;
    o->decoded.facts.callback_refs = 0;
    return ASR_MIC_FACTS_RC_OK;
}
