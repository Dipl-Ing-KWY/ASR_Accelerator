/* P2-004 dispatcher: independent synthetic CSR/provider; no hardware. */
#include "asr_mic_finite_dispatch.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define MUST(expr, want)                                                                           \
    do {                                                                                           \
        int got_ = (int)(expr);                                                                    \
        if (got_ != (int)(want)) {                                                                 \
            fprintf(stderr, "FAIL %s:%d %s got=%d expected=%d\n", __FILE__, __LINE__, #expr, got_, \
                    (int)(want));                                                                  \
            exit(1);                                                                               \
        }                                                                                          \
    } while (0)
#define CHECK(x)                                                                                   \
    do {                                                                                           \
        if (!(x)) {                                                                                \
            fprintf(stderr, "FAIL %s:%d %s\n", __FILE__, __LINE__, #x);                            \
            exit(1);                                                                               \
        }                                                                                          \
    } while (0)
#define M(x) ASR_MIC_FINITE_##x
#define PR(x) ASR_AUDIO_PERIOD_RC_##x
#define FR(x) ASR_MIC_FACTS_RC_##x
#define MAXN 64
#define PERIOD 4096
static unsigned char dma[MAXN][PERIOD * 4], archive[MAXN * PERIOD * 4];
static uint32_t crc32_data(const unsigned char *p, size_t n) {
    uint32_t c = UINT32_C(0xffffffff);
    size_t i;
    unsigned k;
    for (i = 0; i < n; i++) {
        c ^= p[i];
        for (k = 0; k < 8; k++)
            c = (c >> 1) ^ ((c & 1) ? UINT32_C(0xedb88320) : 0);
    }
    return c ^ UINT32_C(0xffffffff);
}
static void fill_pcm(unsigned n) {
    size_t i, j;
    for (i = 0; i < n; i++)
        for (j = 0; j < PERIOD; j++) {
            uint32_t w = (uint32_t)((i * PERIOD + j) * 4099u) & 0x7fffffu;
            if ((i + j) & 1)
                w |= 0xff800000u;
            dma[i][j * 4] = (unsigned char)w;
            dma[i][j * 4 + 1] = (unsigned char)(w >> 8);
            dma[i][j * 4 + 2] = (unsigned char)(w >> 16);
            dma[i][j * 4 + 3] = (unsigned char)(w >> 24);
        }
}
struct fixture {
    struct asr_mic_finite_id id;
    struct asr_mic_dispatch_plan plan;
    struct asr_mic_finite_session session;
    struct asr_audio_period_state period;
    struct asr_audio_period_slot slots[MAXN];
    struct asr_audio_period_slot_config cfg[MAXN];
    struct asr_audio_period_id pid[MAXN];
    struct asr_mic_finite_facts facts;
    uint64_t now;
    unsigned n, events[1024], event_count;
};
enum event {
    EV_CONFIG = 1,
    EV_QUEUE,
    EV_SUBMIT,
    EV_BIND,
    EV_DEVICE,
    EV_ISSUE,
    EV_ARM,
    EV_START,
    EV_CALLBACK,
    EV_BARRIER,
    EV_COPY,
    EV_STOP,
    EV_RESET,
    EV_RELEASE,
    EV_PUBLISH
};
static void event(struct fixture *f, unsigned ev) {
    CHECK(f->event_count < 1024);
    f->events[f->event_count++] = ev;
}
static void period_view(struct fixture *f) {
    asr_audio_period_observe(&f->period, &f->facts.period);
}
static struct asr_mic_finite_view session_view(struct fixture *f) {
    struct asr_mic_finite_view v;
    asr_mic_finite_session_observe(&f->session, &v);
    return v;
}
static struct asr_mic_finite_ticket claim(struct fixture *f, unsigned a) {
    struct asr_mic_finite_ticket t;
    MUST(asr_mic_finite_session_claim(&f->session, &f->id, a, ++f->now, &t), M(RC_OK));
    CHECK(t.id.session_id == 1 && t.id.capture_epoch == 9 && t.action == a && t.serial);
    return t;
}
static void complete(struct fixture *f, struct asr_mic_finite_ticket *t) {
    MUST(asr_mic_finite_session_complete(&f->session, t, M(OUTCOME_OK), M(REASON_NONE), 0,
                                         &f->facts, ++f->now),
         M(RC_OK));
}
static void initialize(struct fixture *f, unsigned mode) {
    unsigned i;
    struct asr_audio_period_view p;
    uint64_t samples = mode ? 262144 : 8192;
    memset(f, 0, sizeof(*f));
    f->id.session_id = 1;
    f->id.capture_epoch = 9;
    f->now = 1;
    f->n = mode ? 64 : 2;
    MUST(asr_mic_finite_dispatch_build_plan(&f->id, mode, &f->plan), FR(OK));
    CHECK(f->plan.expect.id.session_id == 1 && f->plan.expect.id.capture_epoch == 9 &&
          f->plan.expect.mode == mode);
    CHECK(f->plan.samples == samples && f->plan.bytes == samples * 4);
    CHECK(f->plan.period_cfg.slot_count == f->n && f->plan.period_cfg.period_samples == 4096 &&
          f->plan.period_cfg.min_ready == f->n);
    CHECK(f->plan.period_cfg.sample_rate_hz == 48000 && f->plan.period_cfg.valid_bits == 24 &&
          f->plan.period_cfg.recovery_budget_ns == UINT64_C(1000000000));
    CHECK(f->plan.session_cfg.period_samples == 4096 && f->plan.session_cfg.period_count == f->n);
    CHECK(f->plan.session_cfg.config_budget_ns == UINT64_C(3000000000) &&
          f->plan.session_cfg.arm_budget_ns == UINT64_C(1000000000) &&
          f->plan.session_cfg.cleanup_budget_ns == UINT64_C(1000000000));
    CHECK(f->plan.session_cfg.capture_budget_ns ==
          (samples * UINT64_C(1000000000) + 47759) / 47760 + UINT64_C(2000000000));
    for (i = 0; i < f->n; i++) {
        f->cfg[i].buffer_handle = i + 1;
        f->cfg[i].allocation_generation = 1;
        f->cfg[i].capacity_bytes = PERIOD * 4;
    }
    MUST(asr_audio_period_init(&f->period, &f->plan.period_cfg, f->slots, f->cfg, f->now), PR(OK));
    MUST(asr_audio_period_begin_epoch(&f->period, 9, f->now), PR(OK));
    asr_audio_period_observe(&f->period, &p);
    MUST(asr_mic_finite_session_init(&f->session, &f->plan.session_cfg, &p, f->now), M(RC_OK));
}
static void configure_prepare(struct fixture *f) {
    unsigned i;
    struct asr_mic_finite_ticket t = claim(f, M(ACTION_CONFIG));
    event(f, EV_CONFIG);
    f->facts.flags = M(F_CODEC_READY) | M(F_RESET_READY) | M(F_WINDOW_VALID);
    period_view(f);
    complete(f, &t);
    t = claim(f, M(ACTION_PREPARE));
    for (i = 0; i < f->n; i++) {
        event(f, EV_QUEUE);
        MUST(asr_audio_period_queue(&f->period, i, f->now, &f->pid[i]), PR(OK));
        event(f, EV_SUBMIT);
        event(f, EV_BIND);
        MUST(asr_audio_period_bind_cookie(&f->period, &f->pid[i], 100 + i, f->now), PR(OK));
        event(f, EV_DEVICE);
        MUST(asr_audio_period_device(&f->period, &f->pid[i], f->now), PR(OK));
    }
    period_view(f);
    complete(f, &t);
}
struct fake_bus {
    uint32_t regs[48];
    unsigned reads;
    int fail_at;
};
static int csr_read(void *opaque, uint32_t off, uint32_t *value) {
    struct fake_bus *b = (struct fake_bus *)opaque;
    unsigned n = b->reads++;
    if ((int)n == b->fail_at)
        return -5;
    if (off > 0xbc || (off & 3))
        return -22;
    *value = b->regs[off / 4];
    return 0;
}
static void b64(struct fake_bus *b, unsigned off, uint64_t val) {
    b->regs[off / 4] = (uint32_t)val;
    b->regs[off / 4 + 1] = (uint32_t)(val >> 32);
}
static void ready_bus(struct fixture *f, struct fake_bus *b, uint32_t crc) {
    uint64_t count = f->plan.samples, span = ((count - 1) * UINT64_C(100000000) + 47999) / 48000;
    memset(b, 0, sizeof(*b));
    b->fail_at = -1;
    b->regs[0] = 0x4d494346;
    b->regs[1] = 0x80000001;
    b->regs[2] = 0xf2000401;
    b->regs[3] = 0xf2040001;
    b->regs[0x14 / 4] = 0x1b7;
    b->regs[0x20 / 4] = f->plan.expect.mode;
    b->regs[0x2c / 4] = 4096;
    b64(b, 0x30, count);
    b->regs[0x38 / 4] = 18;
    b->regs[0x3c / 4] = 0x00110255;
    b->regs[0x40 / 4] = 100000000;
    b->regs[0x44 / 4] = 100000000;
    b->regs[0x48 / 4] = 12288000;
    b->regs[0x4c / 4] = 3072000;
    b->regs[0x50 / 4] = 48000;
    b64(b, 0x54, count);
    b64(b, 0x5c, count);
    b64(b, 0x64, 0);
    b64(b, 0x6c, 0);
    b->regs[0x74 / 4] = crc;
    b64(b, 0x78, count);
    b->regs[0x80 / 4] = f->n;
    b->regs[0x84 / 4] = crc;
    b64(b, 0x88, 1000);
    b64(b, 0x90, 1000 + span);
    b64(b, 0x98, count);
    b64(b, 0xa0, 123);
    b64(b, 0xa8, 123 + count - 1);
    b64(b, 0xb4, 9);
    b->regs[0xbc / 4] = 54;
}
static void arm_and_start(struct fixture *f) {
    struct asr_mic_finite_ticket t = claim(f, M(ACTION_ISSUE));
    struct asr_mic_dispatch_arm a, bad;
    struct asr_mic_dispatch_output out;
    struct asr_mic_finite_view sv = session_view(f);
    struct asr_audio_period_view pv;
    unsigned i;
    asr_audio_period_observe(&f->period, &pv);
    memset(&a, 0, sizeof(a));
    a.id = f->id;
    a.valid = 1;
    a.consumer_ready = 1;
    a.cr = (f->n << 16) | 0x7001u;
    a.sr = 0x8;
    a.curdesc = 0x1000;
    a.taildesc = 0x1040;
    a.expected_tail = 0x1040;
    a.source_status = 0x107;
    a.source_epoch = 9;
    a.source_limit = f->plan.samples;
    /* Until the provider ISSUE event occurs, the caller must not START. */
    for (i = 0; i < f->n; i++)
        CHECK(f->events[1 + 4 * i] == EV_QUEUE && f->events[2 + 4 * i] == EV_SUBMIT &&
              f->events[3 + 4 * i] == EV_BIND && f->events[4 + 4 * i] == EV_DEVICE);
    event(f, EV_ISSUE);
    bad = a;
    bad.source_epoch = 8;
    bad.source_error = 4;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(STALE));
    CHECK(out.ready_mask == 0 && out.decoded.facts.flags == 0);
    bad = a;
    bad.source_error = 0x100;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(PROTOCOL));
    CHECK(out.decoded.raw_error_mask == 0x100 && !out.decoded.facts.error_mask);
    bad = a;
    bad.source_error = 4;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out),
         FR(SOURCE_ERROR));
    CHECK(out.decoded.reason == M(REASON_SOURCE) && out.decoded.raw_error_mask == 4);
    {
        struct asr_mic_dispatch_plan wrong_plan = f->plan;
        wrong_plan.samples++;
        MUST(asr_mic_finite_dispatch_classify_arm(&wrong_plan, &sv, &pv, &t, &a, &out),
             FR(INVALID));
        CHECK(!out.ready_mask && !out.decoded.facts.flags);
    }
    {
        struct asr_mic_finite_ticket wrong = t;
        struct asr_audio_period_view incomplete = pv;
        struct asr_mic_finite_view invalid = sv;
        wrong.serial = 0;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &wrong, &a, &out),
             FR(INVALID));
        wrong = t;
        wrong.serial++;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &wrong, &a, &out), FR(STALE));
        wrong = t;
        wrong.action = M(ACTION_START);
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &wrong, &a, &out),
             FR(INVALID));
        wrong.serial++;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &wrong, &a, &out),
             FR(INVALID));
        wrong = t;
        wrong.action = M(ACTION_START);
        wrong.id.capture_epoch++;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &wrong, &a, &out),
             FR(INVALID));
        wrong.serial++;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &wrong, &a, &out),
             FR(INVALID));
        wrong = t;
        wrong.action = M(ACTION_START);
        wrong.id.session_id++;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &wrong, &a, &out),
             FR(INVALID));
        incomplete.device_slots--;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &incomplete, &t, &a, &out),
             FR(PROTOCOL));
        incomplete = pv;
        incomplete.capture_epoch++;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &incomplete, &t, &a, &out),
             FR(PROTOCOL));
        invalid.issued = 1;
        MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &invalid, &pv, &t, &a, &out),
             FR(NOT_READY));
    }
    bad = a;
    bad.valid = 0;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(NOT_READY));
    bad = a;
    bad.consumer_ready = 2;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(INVALID));
    bad = a;
    bad.source_limit--;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(PROTOCOL));
    bad = a;
    bad.source_status |= 0x40;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(PROTOCOL));
    bad = a;
    bad.sr |= 0x10;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(DMA_ERROR));
    bad = a;
    bad.cr = 0;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(UNSAFE));
    bad = a;
    bad.taildesc ^= 64;
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &bad, &out), FR(UNSAFE));
    MUST(asr_mic_finite_dispatch_classify_arm(&f->plan, &sv, &pv, &t, &a, &out), FR(OK));
    CHECK(out.ready_mask == 7 && out.decoded.facts.flags == M(F_DMA_ARMED));
    event(f, EV_ARM);
    MUST(asr_audio_period_run(&f->period, 9, out.ready_mask, f->now), PR(OK));
    f->facts = out.decoded.facts;
    period_view(f);
    complete(f, &t);
    t = claim(f, M(ACTION_START));
    event(f, EV_START);
    f->facts.flags = M(F_START_ACCEPTED);
    period_view(f);
    complete(f, &t);
}
static void capture_and_copy(struct fixture *f) {
    struct asr_audio_period_event e;
    struct asr_audio_period_view pv;
    struct asr_mic_finite_view sv = session_view(f);
    struct asr_mic_dispatch_barrier barrier, badbar;
    struct asr_mic_dispatch_output out;
    struct asr_mic_csr_snapshot s;
    struct asr_mic_csr_io io;
    struct fake_bus b;
    struct asr_mic_finite_ticket t;
    struct asr_audio_period_lease lease;
    unsigned i, j;
    uint32_t crc;
    int rc;
    fill_pcm(f->n);
    crc = crc32_data(&dma[0][0], (size_t)f->n * PERIOD * 4);
    /* The early error's epoch is old; the current session must remain healthy. */
    ready_bus(f, &b, crc);
    b64(&b, 0xb4, 8);
    b.regs[0x18 / 4] = 4;
    io.opaque = &b;
    io.read32 = csr_read;
    rc = asr_mic_capture_facts_read_final(&io, &s);
    CHECK(rc == FR(SOURCE_ERROR) && b.reads == 8);
    {
        struct asr_mic_csr_snapshot before = s, malformed = s;
        MUST(asr_mic_capture_facts_classify_prefix(&s), FR(SOURCE_ERROR));
        CHECK(!memcmp(&before, &s, sizeof(s)));
        malformed.anchors_valid &= ~1u;
        MUST(asr_mic_capture_facts_classify_prefix(&malformed), FR(INVALID));
        malformed = s;
        malformed.valid_mask &= ~UINT64_C(1);
        MUST(asr_mic_capture_facts_classify_prefix(&malformed), FR(INVALID));
        malformed = s;
        malformed.io_error = -5;
        MUST(asr_mic_capture_facts_classify_prefix(&malformed), FR(INVALID));
    }
    asr_audio_period_observe(&f->period, &pv);
    memset(&barrier, 0, sizeof(barrier));
    barrier.id = f->id;
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, rc, &s, &barrier, &out),
         FR(STALE));
    CHECK(out.decoded.facts.flags == 0 && session_view(f).first_error_reason == M(REASON_NONE));
    ready_bus(f, &b, crc);
    b.regs[0x18 / 4] = 4;
    io.opaque = &b;
    rc = asr_mic_capture_facts_read_final(&io, &s);
    CHECK(rc == FR(SOURCE_ERROR) && b.reads == 8);
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, rc, &s, &barrier, &out),
         FR(SOURCE_ERROR));
    CHECK(out.decoded.reason == M(REASON_SOURCE) && out.decoded.raw_error_mask == 4 &&
          !out.decoded.facts.flags);
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, FR(NOT_READY), &s, &barrier,
                                                  &out),
         FR(INVALID));
    ready_bus(f, &b, crc);
    b.regs[0x14 / 4] &= ~32u;
    io.opaque = &b;
    rc = asr_mic_capture_facts_read_final(&io, &s);
    CHECK(rc == FR(NOT_READY) && b.reads == 8);
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, rc, &s, &barrier, &out),
         FR(NOT_READY));
    ready_bus(f, &b, crc);
    b.regs[0x14 / 4] |= 0x200u;
    io.opaque = &b;
    rc = asr_mic_capture_facts_read_final(&io, &s);
    CHECK(rc == FR(PROTOCOL) && b.reads == 8);
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, rc, &s, &barrier, &out),
         FR(PROTOCOL));
    /* Reverse provider callbacks; period core only publishes leases in order. */
    for (i = f->n; i > 0; i--) {
        unsigned k = i - 1;
        memset(&e, 0, sizeof(e));
        e.id = f->pid[k];
        e.cookie = 100 + k;
        e.actual_bytes = PERIOD * 4;
        e.outcome = ASR_AUDIO_PERIOD_EVENT_OK;
        event(f, EV_CALLBACK);
        MUST(asr_audio_period_complete(&f->period, &e, f->now), PR(OK));
    }
    asr_audio_period_observe(&f->period, &pv);
    ready_bus(f, &b, crc);
    io.opaque = &b;
    MUST(asr_mic_capture_facts_read_final(&io, &s), FR(OK));
    CHECK(b.reads == 48);
    barrier.valid = 1;
    barrier.irq_synced = 1;
    barrier.callbacks_synced = 1;
    barrier.context_refs = 0;
    badbar = barrier;
    badbar.callbacks_synced = 0;
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, FR(OK), &s, &badbar, &out),
         FR(NOT_READY));
    badbar = barrier;
    badbar.id.capture_epoch++;
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, FR(OK), &s, &badbar, &out),
         FR(STALE));
    badbar = barrier;
    badbar.valid = 2;
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, FR(OK), &s, &badbar, &out),
         FR(INVALID));
    {
        struct asr_mic_csr_snapshot bad = s;
        struct asr_audio_period_view waiting = pv;
        bad.regs[0x84 / 4] ^= 1;
        MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, FR(OK), &bad, &barrier,
                                                      &out),
             FR(CRC));
        waiting.complete_slots--;
        waiting.device_slots++;
        MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &waiting, FR(OK), &s, &barrier,
                                                      &out),
             FR(NOT_READY));
        waiting = pv;
        waiting.lease_refs = 1;
        MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &waiting, FR(OK), &s, &barrier,
                                                      &out),
             FR(PROTOCOL));
    }
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, FR(CRC), &s, &barrier, &out),
         FR(INVALID));
    MUST(asr_mic_finite_dispatch_classify_capture(&f->plan, &sv, &pv, FR(OK), &s, &barrier, &out),
         FR(OK));
    CHECK(out.ready_mask == 0 && out.decoded.period_proof_mask == 0 &&
          out.decoded.facts.source_crc32 == crc);
    CHECK(out.decoded.facts.flags ==
          (M(F_CODEC_READY) | M(F_RESET_READY) | M(F_WINDOW_VALID) | M(F_SOURCE_CLOSED) |
           M(F_DRAINED) | M(F_SOURCE_VALID) | M(F_CLOCK_VALID) | M(F_CALLBACKS_DRAINED)));
    event(f, EV_BARRIER);
    f->facts = out.decoded.facts;
    MUST(asr_mic_finite_session_capture(&f->session, &f->id, &f->facts, ++f->now), M(RC_OK));
    t = claim(f, M(ACTION_COPY));
    for (i = 0; i < f->n; i++) {
        MUST(asr_audio_period_acquire(&f->period, f->now, &lease), PR(OK));
        CHECK(lease.key.period.sequence == i && lease.buffer_handle == i + 1 &&
              lease.length_bytes == PERIOD * 4);
        for (j = 0; j < PERIOD; j++)
            CHECK(dma[i][j * 4 + 3] == ((dma[i][j * 4 + 2] & 128) ? 255 : 0));
        memcpy(archive + (size_t)i * PERIOD * 4, dma[i], PERIOD * 4);
        event(f, EV_COPY);
        MUST(asr_audio_period_release(&f->period, &lease.key, f->now), PR(OK));
        MUST(asr_audio_period_retire_descriptor(&f->period, &f->pid[i], f->now), PR(OK));
    }
    CHECK(crc32_data(archive, (size_t)f->n * PERIOD * 4) == crc);
    f->facts.flags = M(F_GUARDS_OK) | M(F_PCM_OK) | M(F_ARCHIVE_SEALED);
    f->facts.cpu_crc32 = crc;
    f->facts.archive_bytes = f->plan.bytes;
    f->facts.copied_periods = f->facts.released_periods = f->n;
    period_view(f);
    complete(f, &t);
}
static void stop_reset_publish(struct fixture *f, int success) {
    struct asr_mic_finite_ticket t;
    struct asr_mic_finite_view v;
    struct asr_mic_dma_stop_diagnostics diag;
    struct asr_mic_dispatch_output out;
    MUST(asr_audio_period_close(&f->period, f->now), PR(OK));
    t = claim(f, M(ACTION_STOP));
    event(f, EV_STOP);
    memset(&diag, 0, sizeof(diag));
    diag.id = f->id;
    diag.valid = 1;
    diag.sr = 9;
    diag.irq_synced = diag.callbacks_synced = 1;
    MUST(asr_mic_capture_facts_decode_stop(&f->plan.expect, &diag, &out.decoded), FR(OK));
    MUST(asr_audio_period_stop_proof(&f->period, 9, out.decoded.period_proof_mask, f->now), PR(OK));
    f->facts.flags = out.decoded.facts.flags;
    period_view(f);
    complete(f, &t);
    t = claim(f, M(ACTION_RESET));
    event(f, EV_RESET);
    MUST(asr_audio_period_stop_proof(&f->period, 9, ASR_AUDIO_PERIOD_PROOF_ALL, f->now), PR(OK));
    f->facts.flags = M(F_SOURCE_QUIET) | M(F_STREAM_CLEAR) | M(F_RESET_READY);
    period_view(f);
    complete(f, &t);
    t = claim(f, M(ACTION_RELEASE));
    event(f, EV_RELEASE);
    f->facts.flags = M(F_RESOURCES_RELEASED);
    period_view(f);
    complete(f, &t);
    MUST(asr_mic_finite_session_publish(&f->session, &f->id, ++f->now), M(RC_OK));
    event(f, EV_PUBLISH);
    v = session_view(f);
    if (success) {
        CHECK(v.result == M(RESULT_SUCCESS) && v.publication_count == 1 && v.record_published &&
              v.resources_released);
        CHECK(!memcmp(archive, dma, (size_t)f->n * PERIOD * 4));
    } else
        CHECK(v.result == M(RESULT_ERROR) && !v.publication_count && !v.record_published &&
              v.resources_released);
}
static void normal(unsigned mode) {
    struct fixture f;
    initialize(&f, mode);
    configure_prepare(&f);
    arm_and_start(&f);
    capture_and_copy(&f);
    stop_reset_publish(&f, 1);
    CHECK(f.events[f.event_count - 4] == EV_STOP && f.events[f.event_count - 3] == EV_RESET &&
          f.events[f.event_count - 2] == EV_RELEASE && f.events[f.event_count - 1] == EV_PUBLISH);
    printf("PASS mic finite dispatch %s\n", mode ? "long" : "short");
}

static void failed_read(void) {
    struct fixture f;
    struct fake_bus bus;
    struct asr_mic_csr_io io;
    struct asr_mic_csr_snapshot snap;
    struct asr_mic_finite_view sv;
    struct asr_audio_period_view pv;
    struct asr_mic_dispatch_output out;
    struct asr_mic_dispatch_barrier barrier;
    int rc;
    initialize(&f, 0);
    configure_prepare(&f);
    arm_and_start(&f);
    ready_bus(&f, &bus, 0);
    bus.fail_at = 8;
    io.opaque = &bus;
    io.read32 = csr_read;
    rc = asr_mic_capture_facts_read_final(&io, &snap);
    CHECK(rc == FR(IO) && bus.reads == 9);
    sv = session_view(&f);
    asr_audio_period_observe(&f.period, &pv);
    memset(&barrier, 0, sizeof(barrier));
    barrier.id = f.id;
    MUST(asr_mic_finite_dispatch_classify_capture(&f.plan, &sv, &pv, rc, &snap, &barrier, &out),
         FR(IO));
    CHECK(!out.decoded.facts.flags && !out.ready_mask);
    MUST(asr_mic_finite_session_fail(&f.session, &f.id, M(REASON_SOURCE), 5, ++f.now), M(RC_OK));
    stop_reset_publish(&f, 0);
    puts("PASS mic finite dispatch injected IO");
}
static void cancelled_partial_prepare(void) {
    struct fixture f;
    struct asr_mic_finite_ticket t, denied;
    struct asr_audio_period_view pv;
    struct asr_mic_finite_view sv;
    initialize(&f, 0);
    t = claim(&f, M(ACTION_CONFIG));
    f.facts.flags = M(F_CODEC_READY) | M(F_RESET_READY) | M(F_WINDOW_VALID);
    period_view(&f);
    complete(&f, &t);
    t = claim(&f, M(ACTION_PREPARE));
    event(&f, EV_QUEUE);
    MUST(asr_audio_period_queue(&f.period, 0, f.now, &f.pid[0]), PR(OK));
    event(&f, EV_SUBMIT);
    event(&f, EV_BIND);
    MUST(asr_audio_period_bind_cookie(&f.period, &f.pid[0], 100, f.now), PR(OK));
    event(&f, EV_DEVICE);
    MUST(asr_audio_period_device(&f.period, &f.pid[0], f.now), PR(OK));
    MUST(asr_mic_finite_session_cancel(&f.session, &f.id, ++f.now), M(RC_OK));
    MUST(asr_audio_period_close(&f.period, f.now), PR(OK));
    asr_audio_period_observe(&f.period, &pv);
    CHECK(pv.descriptor_refs == 1);
    MUST(asr_mic_finite_session_claim(&f.session, &f.id, M(ACTION_STOP), f.now, &denied),
         M(RC_BUSY));
    MUST(asr_mic_finite_session_complete(&f.session, &t, M(OUTCOME_SKIPPED), M(REASON_NONE), 0,
                                         NULL, ++f.now),
         M(RC_OK));
    t = claim(&f, M(ACTION_STOP));
    event(&f, EV_STOP);
    MUST(asr_audio_period_stop_proof(
             &f.period, 9,
             ASR_AUDIO_PERIOD_PROOF_DMA_QUIET | ASR_AUDIO_PERIOD_PROOF_CALLBACKS_DRAINED, f.now),
         PR(OK));
    asr_audio_period_observe(&f.period, &pv);
    CHECK(pv.descriptor_refs == 1);
    f.facts.flags = M(F_DMA_QUIET) | M(F_CALLBACKS_DRAINED);
    period_view(&f);
    complete(&f, &t);
    t = claim(&f, M(ACTION_RESET));
    event(&f, EV_RESET);
    MUST(asr_audio_period_stop_proof(&f.period, 9, ASR_AUDIO_PERIOD_PROOF_ALL, f.now), PR(OK));
    asr_audio_period_observe(&f.period, &pv);
    CHECK(pv.descriptor_refs == 0);
    f.facts.flags = M(F_SOURCE_QUIET) | M(F_STREAM_CLEAR) | M(F_RESET_READY);
    period_view(&f);
    complete(&f, &t);
    t = claim(&f, M(ACTION_RELEASE));
    event(&f, EV_RELEASE);
    f.facts.flags = M(F_RESOURCES_RELEASED);
    period_view(&f);
    complete(&f, &t);
    MUST(asr_mic_finite_session_publish(&f.session, &f.id, ++f.now), M(RC_OK));
    sv = session_view(&f);
    CHECK(sv.result == M(RESULT_CANCELLED) && !sv.record_published && sv.resources_released);
    for (unsigned i = 0; i < f.event_count; i++)
        CHECK(f.events[i] != EV_ISSUE && f.events[i] != EV_START);
    puts("PASS mic finite dispatch partial prepare cancel");
}
int main(void) {
    struct asr_mic_dispatch_plan plan;
    struct asr_mic_finite_id id = {1, 9};
    MUST(asr_mic_capture_facts_classify_prefix(NULL), FR(INVALID));
    MUST(asr_mic_finite_dispatch_build_plan(NULL, 0, &plan), FR(INVALID));
    MUST(asr_mic_finite_dispatch_build_plan(&id, 2, &plan), FR(INVALID));
    MUST(asr_mic_finite_dispatch_build_plan(&id, 0, NULL), FR(INVALID));
    id.session_id = 0;
    MUST(asr_mic_finite_dispatch_build_plan(&id, 0, &plan), FR(INVALID));
    normal(0);
    normal(1);
    failed_read();
    cancelled_partial_prepare();
    puts("PASS mic finite dispatch ALL");
    return 0;
}
