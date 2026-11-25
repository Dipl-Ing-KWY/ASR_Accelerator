/* SPDX-License-Identifier: GPL-2.0 */
#include "asr_mic_capture_facts.h"
#include "asr_mic_finite_board_generated.h"
#ifdef __KERNEL__
#include <linux/string.h>
#else
#include <string.h>
#endif
#define U32MAX_VALUE (~(asr_mic_facts_u32)0)
#define REG(s, name) ((s)->regs[ASR_MIC_PS_REG_##name / 4u])

static int valid_expect(const struct asr_mic_facts_expect *e) {
    return e && e->id.session_id && e->id.capture_epoch &&
           (e->mode == ASR_MIC_PS_MODE_SHORT || e->mode == ASR_MIC_PS_MODE_LONG);
}
static asr_mic_facts_u64 pair(const struct asr_mic_csr_snapshot *s, asr_mic_facts_u32 lo,
                              asr_mic_facts_u32 hi) {
    return (asr_mic_facts_u64)s->regs[lo / 4u] | ((asr_mic_facts_u64)s->regs[hi / 4u] << 32);
}
static asr_mic_facts_u64 difference(asr_mic_facts_u64 a, asr_mic_facts_u64 b) {
    return a > b ? a - b : b - a;
}
static enum asr_mic_facts_rc read_one(const struct asr_mic_csr_io *io,
                                      struct asr_mic_csr_snapshot *s, asr_mic_facts_u32 off,
                                      asr_mic_facts_u32 *value) {
    asr_mic_facts_u32 temporary;
    int rc = io->read32(io->opaque, off, &temporary);
    if (rc) {
        s->io_failed_offset = off;
        s->io_error = rc;
        return rc < 0 ? ASR_MIC_FACTS_RC_IO : ASR_MIC_FACTS_RC_INVALID;
    }
    *value = temporary;
    return ASR_MIC_FACTS_RC_OK;
}
static enum asr_mic_facts_rc body_read(const struct asr_mic_csr_io *io,
                                       struct asr_mic_csr_snapshot *s, asr_mic_facts_u32 off) {
    asr_mic_facts_u32 value;
    enum asr_mic_facts_rc rc = read_one(io, s, off, &value);
    if (rc == ASR_MIC_FACTS_RC_OK) {
        s->regs[off / 4] = value;
        s->valid_mask |= (asr_mic_facts_u64)1 << (off / 4);
    }
    return rc;
}
static enum asr_mic_facts_rc anchors(const struct asr_mic_csr_io *io,
                                     struct asr_mic_csr_snapshot *s, int after) {
    const asr_mic_facts_u32 offsets[4] = {ASR_MIC_PS_REG_STATUS, ASR_MIC_PS_REG_ERROR,
                                          ASR_MIC_PS_REG_ACTIVE_EPOCH_LO,
                                          ASR_MIC_PS_REG_ACTIVE_EPOCH_HI};
    asr_mic_facts_u32 value, i;
    asr_mic_facts_u64 *epoch = after ? &s->epoch_after : &s->epoch_before;
    for (i = 0; i < 4; ++i) {
        enum asr_mic_facts_rc rc = read_one(io, s, offsets[i], &value);
        if (rc != ASR_MIC_FACTS_RC_OK)
            return rc;
        if (i == 0) {
            if (after)
                s->status_after = value;
            else
                s->status_before = value;
        } else if (i == 1) {
            if (after)
                s->error_after = value;
            else
                s->error_before = value;
        } else if (i == 2)
            *epoch = value;
        else
            *epoch |= (asr_mic_facts_u64)value << 32;
        s->anchors_valid |= 1u << (i + (after ? 4 : 0));
    }
    return ASR_MIC_FACTS_RC_OK;
}
enum asr_mic_facts_rc asr_mic_capture_facts_classify_prefix(const struct asr_mic_csr_snapshot *s) {
    const asr_mic_facts_u32 ready =
        ASR_MIC_PS_STATUS_SOURCE_VALID | ASR_MIC_PS_STATUS_CLOCK_VALID | ASR_MIC_PS_STATUS_DRAINED;
    const asr_mic_facts_u64 id_mask = ((asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_ID / 4)) |
                                      ((asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_ABI / 4)) |
                                      ((asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_BUILD / 4)) |
                                      ((asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_CONFIG_ID / 4));
    if (!s || (s->anchors_valid & 0x0fu) != 0x0fu || (s->valid_mask & id_mask) != id_mask ||
        s->io_error != 0)
        return ASR_MIC_FACTS_RC_INVALID;
    if (REG(s, ID) != ASR_MIC_PS_IP_ID || REG(s, ABI) != ASR_MIC_PS_ABI_ID ||
        REG(s, BUILD) != ASR_MIC_PS_BUILD_ID || REG(s, CONFIG_ID) != ASR_MIC_PS_CONFIG_ID ||
        (s->status_before & ~ASR_MIC_PS_STATUS_MASK) || (s->error_before & ~ASR_MIC_PS_ERROR_MASK))
        return ASR_MIC_FACTS_RC_PROTOCOL;
    if (s->error_before)
        return ASR_MIC_FACTS_RC_SOURCE_ERROR;
    if (s->status_before & ASR_MIC_PS_STATUS_FAULT)
        return ASR_MIC_FACTS_RC_PROTOCOL;
    if ((s->status_before & ready) != ready)
        return ASR_MIC_FACTS_RC_NOT_READY;
    return ASR_MIC_FACTS_RC_OK;
}
enum asr_mic_facts_rc asr_mic_capture_facts_read_final(const struct asr_mic_csr_io *io,
                                                       struct asr_mic_csr_snapshot *s) {
    const asr_mic_facts_u32 id_offsets[4] = {ASR_MIC_PS_REG_ID, ASR_MIC_PS_REG_ABI,
                                             ASR_MIC_PS_REG_BUILD, ASR_MIC_PS_REG_CONFIG_ID};
    asr_mic_facts_u32 i, off;
    enum asr_mic_facts_rc rc;
    if (!s)
        return ASR_MIC_FACTS_RC_INVALID;
    memset(s, 0, sizeof(*s));
    s->io_failed_offset = U32MAX_VALUE;
    if (!io || !io->read32)
        return ASR_MIC_FACTS_RC_INVALID;
    for (i = 0; i < 4; ++i) {
        rc = body_read(io, s, id_offsets[i]);
        if (rc)
            return rc;
    }
    rc = anchors(io, s, 0);
    if (rc)
        return rc;
    rc = asr_mic_capture_facts_classify_prefix(s);
    if (rc)
        return rc;
    rc = body_read(io, s, ASR_MIC_PS_REG_MODE);
    if (rc)
        return rc;
    for (off = ASR_MIC_PS_REG_PERIOD_SAMPLES; off <= ASR_MIC_PS_REG_FIFO_HIGH_WATER; off += 4) {
        rc = body_read(io, s, off);
        if (rc)
            return rc;
    }
    rc = body_read(io, s, ASR_MIC_PS_REG_I2C_BYTE_ACK_COUNT);
    if (rc)
        return rc;
    return anchors(io, s, 1);
}
static asr_mic_facts_u64 required_mask(void) {
    asr_mic_facts_u64 m = 0;
    asr_mic_facts_u32 o;
    m |= (asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_ID / 4);
    m |= (asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_ABI / 4);
    m |= (asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_BUILD / 4);
    m |= (asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_CONFIG_ID / 4);
    m |= (asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_MODE / 4);
    for (o = ASR_MIC_PS_REG_PERIOD_SAMPLES; o <= ASR_MIC_PS_REG_FIFO_HIGH_WATER; o += 4)
        m |= (asr_mic_facts_u64)1 << (o / 4);
    m |= (asr_mic_facts_u64)1 << (ASR_MIC_PS_REG_I2C_BYTE_ACK_COUNT / 4);
    return m;
}
static enum asr_mic_facts_rc fail(struct asr_mic_facts_decoded *out, enum asr_mic_facts_rc rc,
                                  asr_mic_facts_u32 reason) {
    out->reason = reason;
    return rc;
}
enum asr_mic_facts_rc asr_mic_capture_facts_decode_final(const struct asr_mic_facts_expect *e,
                                                         const struct asr_mic_csr_snapshot *s,
                                                         struct asr_mic_facts_decoded *out) {
    const asr_mic_facts_u32 final_flags =
        ASR_MIC_PS_STATUS_CODEC_READY | ASR_MIC_PS_STATUS_RESET_READY |
        ASR_MIC_PS_STATUS_CONFIGURED | ASR_MIC_PS_STATUS_SOURCE_CLOSED | ASR_MIC_PS_STATUS_DRAINED |
        ASR_MIC_PS_STATUS_SOURCE_VALID | ASR_MIC_PS_STATUS_CLOCK_VALID;
    asr_mic_facts_u64 l, source, push, drop, gap, axis, ref_count, first, last, first_lr, last_lr;
    asr_mic_facts_u64 m, b, r, span, span_min, span_max;
    asr_mic_facts_u32 n, err;
    if (!out)
        return ASR_MIC_FACTS_RC_INVALID;
    memset(out, 0, sizeof(*out));
    if (!valid_expect(e) || !s || (s->anchors_valid & ~0xffu) || s->io_error > 0)
        return ASR_MIC_FACTS_RC_INVALID;
    if (s->io_error < 0)
        return ASR_MIC_FACTS_RC_IO;
    if (s->io_failed_offset != U32MAX_VALUE || s->anchors_valid != 0xffu ||
        s->valid_mask != required_mask())
        return ASR_MIC_FACTS_RC_INVALID;
    err = s->error_before | s->error_after;
    out->raw_error_mask = err;
    if (REG(s, ID) != ASR_MIC_PS_IP_ID || REG(s, ABI) != ASR_MIC_PS_ABI_ID ||
        REG(s, BUILD) != ASR_MIC_PS_BUILD_ID || REG(s, CONFIG_ID) != ASR_MIC_PS_CONFIG_ID)
        return fail(out, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (s->epoch_before != s->epoch_after)
        return ASR_MIC_FACTS_RC_UNSTABLE;
    if (s->epoch_before != e->id.capture_epoch)
        return ASR_MIC_FACTS_RC_STALE;
    if (((s->status_before | s->status_after) & ~ASR_MIC_PS_STATUS_MASK) ||
        (err & ~ASR_MIC_PS_ERROR_MASK))
        return fail(out, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (err) {
        out->facts.error_mask = err;
        return fail(out, ASR_MIC_FACTS_RC_SOURCE_ERROR, ASR_MIC_FINITE_REASON_SOURCE);
    }
    if ((s->status_before | s->status_after) & ASR_MIC_PS_STATUS_FAULT)
        return fail(out, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    if (s->status_before != s->status_after)
        return ASR_MIC_FACTS_RC_UNSTABLE;
    if ((s->status_before & final_flags) != final_flags)
        return ASR_MIC_FACTS_RC_NOT_READY;
    n = e->mode == ASR_MIC_PS_MODE_LONG ? ASR_MIC_PS_LONG_PERIODS : ASR_MIC_PS_SHORT_PERIODS;
    l = e->mode == ASR_MIC_PS_MODE_LONG ? ASR_MIC_PS_LONG_SAMPLES : ASR_MIC_PS_SHORT_SAMPLES;
    span_min =
        e->mode == ASR_MIC_PS_MODE_LONG ? ASR_MIC_PS_LONG_SPAN_MIN : ASR_MIC_PS_SHORT_SPAN_MIN;
    span_max =
        e->mode == ASR_MIC_PS_MODE_LONG ? ASR_MIC_PS_LONG_SPAN_MAX : ASR_MIC_PS_SHORT_SPAN_MAX;
    if (REG(s, MODE) != e->mode || REG(s, PERIOD_SAMPLES) != ASR_MIC_PS_PERIOD_SAMPLES ||
        pair(s, ASR_MIC_PS_REG_LIMIT_LO, ASR_MIC_PS_REG_LIMIT_HI) != l ||
        REG(s, I2C_ACK_COUNT) != ASR_MIC_PS_I2C_WRITES ||
        REG(s, I2C_BYTE_ACK_COUNT) != ASR_MIC_PS_I2C_BYTE_ACKS ||
        REG(s, I2C_LAST_WRITE) != ASR_MIC_PS_I2C_LAST_WRITE)
        return fail(out, ASR_MIC_FACTS_RC_PROTOCOL, ASR_MIC_FINITE_REASON_PROTOCOL);
    source = pair(s, ASR_MIC_PS_REG_SOURCE_COUNT_LO, ASR_MIC_PS_REG_SOURCE_COUNT_HI);
    push = pair(s, ASR_MIC_PS_REG_FIFO_PUSH_COUNT_LO, ASR_MIC_PS_REG_FIFO_PUSH_COUNT_HI);
    drop = pair(s, ASR_MIC_PS_REG_DROP_COUNT_LO, ASR_MIC_PS_REG_DROP_COUNT_HI);
    gap = pair(s, ASR_MIC_PS_REG_FIRST_GAP_LO, ASR_MIC_PS_REG_FIRST_GAP_HI);
    axis = pair(s, ASR_MIC_PS_REG_AXIS_COUNT_LO, ASR_MIC_PS_REG_AXIS_COUNT_HI);
    ref_count = pair(s, ASR_MIC_PS_REG_REF_SAMPLE_COUNT_LO, ASR_MIC_PS_REG_REF_SAMPLE_COUNT_HI);
    if (source != l || push != l || axis != l || ref_count != l || drop || gap ||
        REG(s, AXIS_PACKETS) != n)
        return fail(out, ASR_MIC_FACTS_RC_COUNTS, ASR_MIC_FINITE_REASON_COUNTS);
    if (REG(s, SOURCE_CRC32) != REG(s, AXIS_CRC32))
        return fail(out, ASR_MIC_FACTS_RC_CRC, ASR_MIC_FINITE_REASON_CRC);
    m = REG(s, MCLK_EDGES);
    b = REG(s, BCLK_EDGES);
    r = REG(s, LRCK_EDGES);
    first = pair(s, ASR_MIC_PS_REG_FIRST_SAMPLE_REF_LO, ASR_MIC_PS_REG_FIRST_SAMPLE_REF_HI);
    last = pair(s, ASR_MIC_PS_REG_LAST_SAMPLE_REF_LO, ASR_MIC_PS_REG_LAST_SAMPLE_REF_HI);
    first_lr = pair(s, ASR_MIC_PS_REG_FIRST_LRCK_COUNT_LO, ASR_MIC_PS_REG_FIRST_LRCK_COUNT_HI);
    last_lr = pair(s, ASR_MIC_PS_REG_LAST_LRCK_COUNT_LO, ASR_MIC_PS_REG_LAST_LRCK_COUNT_HI);
    if (REG(s, REF_HZ) != ASR_MIC_PS_REF_HZ ||
        REG(s, REF_WINDOW_CYCLES) != ASR_MIC_PS_REF_WINDOW_CYCLES || !m || !b || !r ||
        difference(m, 4 * b) > ASR_MIC_PS_CLOCK_MCLK_BCLK_TOLERANCE ||
        difference(b, 64 * r) > ASR_MIC_PS_CLOCK_BCLK_LRCK_TOLERANCE ||
        r < ASR_MIC_PS_CLOCK_MIN_HZ || r > ASR_MIC_PS_CLOCK_MAX_HZ || last <= first ||
        last_lr < first_lr || last_lr - first_lr != l - 1)
        return fail(out, ASR_MIC_FACTS_RC_CLOCK, ASR_MIC_FINITE_REASON_SOURCE);
    span = last - first;
    if (span < span_min || span > span_max)
        return fail(out, ASR_MIC_FACTS_RC_CLOCK, ASR_MIC_FINITE_REASON_SOURCE);
    out->facts.flags = ASR_MIC_FINITE_F_CODEC_READY | ASR_MIC_FINITE_F_RESET_READY |
                       ASR_MIC_FINITE_F_WINDOW_VALID | ASR_MIC_FINITE_F_SOURCE_CLOSED |
                       ASR_MIC_FINITE_F_DRAINED | ASR_MIC_FINITE_F_SOURCE_VALID |
                       ASR_MIC_FINITE_F_CLOCK_VALID;
    out->facts.source_count = source;
    out->facts.push_count = push;
    out->facts.drop_count = drop;
    out->facts.axis_count = axis;
    out->facts.ref_sample_count = ref_count;
    out->facts.axis_packets = n;
    out->facts.source_crc32 = REG(s, SOURCE_CRC32);
    out->facts.axis_crc32 = REG(s, AXIS_CRC32);
    return ASR_MIC_FACTS_RC_OK;
}
enum asr_mic_facts_rc
asr_mic_capture_facts_decode_stop(const struct asr_mic_facts_expect *e,
                                  const struct asr_mic_dma_stop_diagnostics *d,
                                  struct asr_mic_facts_decoded *out) {
    if (!out)
        return ASR_MIC_FACTS_RC_INVALID;
    memset(out, 0, sizeof(*out));
    if (!valid_expect(e) || !d || !d->id.session_id || !d->id.capture_epoch || d->valid > 1 ||
        d->irq_synced > 1 || d->callbacks_synced > 1 || d->terminate_rc > 0)
        return ASR_MIC_FACTS_RC_INVALID;
    if (d->id.session_id != e->id.session_id || d->id.capture_epoch != e->id.capture_epoch)
        return ASR_MIC_FACTS_RC_STALE;
    if (!d->valid)
        return ASR_MIC_FACTS_RC_NOT_READY;
    if (d->terminate_rc < 0)
        return fail(out, ASR_MIC_FACTS_RC_DMA_ERROR, ASR_MIC_FINITE_REASON_STOP);
    if (d->sr & ASR_MIC_PS_DMA_SR_ERRORS)
        return fail(out, ASR_MIC_FACTS_RC_DMA_ERROR, ASR_MIC_FINITE_REASON_DMA);
    if ((d->cr & (ASR_MIC_PS_DMA_CR_RUN | ASR_MIC_PS_DMA_CR_RESET)) ||
        !(d->sr & ASR_MIC_PS_DMA_SR_HALTED) || !(d->sr & ASR_MIC_PS_DMA_SR_SG) ||
        (d->sr & ASR_MIC_PS_DMA_SR_IRQS) || !d->irq_synced || !d->callbacks_synced ||
        d->context_refs || d->executor_refs)
        return fail(out, ASR_MIC_FACTS_RC_UNSAFE, ASR_MIC_FINITE_REASON_STOP);
    out->facts.flags = ASR_MIC_FINITE_F_DMA_QUIET | ASR_MIC_FINITE_F_CALLBACKS_DRAINED;
    out->period_proof_mask = ASR_AUDIO_PERIOD_PROOF_DMA_QUIET |
                             ASR_AUDIO_PERIOD_PROOF_CALLBACKS_DRAINED |
                             ASR_AUDIO_PERIOD_PROOF_EXECUTOR_QUIET;
    return ASR_MIC_FACTS_RC_OK;
}
