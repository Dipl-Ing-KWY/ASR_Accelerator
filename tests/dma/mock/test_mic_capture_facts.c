/* Independent P2-004 CSR facts tests: synthetic values, no board or MMIO. */
#include "asr_mic_capture_facts.h"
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
#define CHECK(cond)                                                                                \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            fprintf(stderr, "FAIL %s:%d %s\n", __FILE__, __LINE__, #cond);                         \
            exit(1);                                                                               \
        }                                                                                          \
    } while (0)

/* Explicit specification order; intentionally independent of generated constants. */
static const uint32_t order[48] = {
    0x00, 0x04, 0x08, 0x0c, 0x14, 0x18, 0xb4, 0xb8, 0x20, 0x2c, 0x30, 0x34, 0x38, 0x3c, 0x40, 0x44,
    0x48, 0x4c, 0x50, 0x54, 0x58, 0x5c, 0x60, 0x64, 0x68, 0x6c, 0x70, 0x74, 0x78, 0x7c, 0x80, 0x84,
    0x88, 0x8c, 0x90, 0x94, 0x98, 0x9c, 0xa0, 0xa4, 0xa8, 0xac, 0xb0, 0xbc, 0x14, 0x18, 0xb4, 0xb8};
struct bus {
    uint32_t reg[48];
    int n, fail, fail_rc;
    uint32_t wrong;
    int mismatch, change_after, poison_fail;
};
static int fake_read(void *opaque, uint32_t offset, uint32_t *value) {
    struct bus *b = (struct bus *)opaque;
    int n = b->n++;
    if (n >= 48 || offset != order[n]) {
        b->mismatch = 1;
        b->wrong = offset;
        return -22;
    }
    if (n == b->fail) {
        if (b->poison_fail)
            *value = UINT32_C(0xdeadbeef);
        return b->fail_rc ? b->fail_rc : -5;
    }
    *value = b->reg[offset / 4];
    if (b->change_after && n >= 44)
        *value ^= (uint32_t)(1u << (n - 44));
    return 0;
}
static void set64(struct bus *b, unsigned off, uint64_t value) {
    b->reg[off / 4] = (uint32_t)value;
    b->reg[off / 4 + 1] = (uint32_t)(value >> 32);
}
static void seed_bus(struct bus *b, unsigned mode) {
    uint64_t count = mode ? 262144 : 8192;
    uint64_t span = ((count - 1) * UINT64_C(100000000) + 47999) / 48000;
    memset(b, 0, sizeof(*b));
    b->fail = -1;
    b->reg[0] = 0x4d494346;
    b->reg[1] = 0x80000001;
    b->reg[2] = 0xf2000401;
    b->reg[3] = 0xf2040001;
    b->reg[0x14 / 4] = 0x1b7;
    b->reg[0x20 / 4] = mode;
    b->reg[0x2c / 4] = 4096;
    set64(b, 0x30, count);
    b->reg[0x38 / 4] = 18;
    b->reg[0x3c / 4] = 0x00110255;
    b->reg[0x40 / 4] = 100000000;
    b->reg[0x44 / 4] = 100000000;
    b->reg[0x48 / 4] = 12288000;
    b->reg[0x4c / 4] = 3072000;
    b->reg[0x50 / 4] = 48000;
    set64(b, 0x54, count);
    set64(b, 0x5c, count);
    set64(b, 0x64, 0);
    set64(b, 0x6c, 0);
    b->reg[0x74 / 4] = 0x71234567;
    set64(b, 0x78, count);
    b->reg[0x80 / 4] = mode ? 64 : 2;
    b->reg[0x84 / 4] = 0x71234567;
    set64(b, 0x88, 1000);
    set64(b, 0x90, 1000 + span);
    set64(b, 0x98, count);
    set64(b, 0xa0, 123);
    set64(b, 0xa8, 123 + count - 1);
    b->reg[0xb0 / 4] = 512;
    set64(b, 0xb4, 9);
    b->reg[0xbc / 4] = 54;
}
static void reads(void) {
    struct bus b;
    struct asr_mic_csr_io io;
    struct asr_mic_csr_snapshot s;
    int i;
    seed_bus(&b, 0);
    io.opaque = &b;
    io.read32 = fake_read;
    MUST(asr_mic_capture_facts_read_final(&io, &s), 0);
    CHECK(b.n == 48 && !b.mismatch);
    CHECK(s.anchors_valid == 255 && s.io_failed_offset == UINT32_MAX && s.io_error == 0);
    CHECK(s.status_before == b.reg[0x14 / 4] && s.error_before == b.reg[0x18 / 4]);
    CHECK(s.epoch_before == ((uint64_t)b.reg[0xb8 / 4] << 32 | b.reg[0xb4 / 4]));
    b.n = 0;
    b.change_after = 1;
    MUST(asr_mic_capture_facts_read_final(&io, &s), 0);
    CHECK(s.status_after == (s.status_before ^ 1u) && s.error_after == (s.error_before ^ 2u));
    CHECK(s.epoch_after == (s.epoch_before ^ (UINT64_C(4) | (UINT64_C(8) << 32))));
    for (i = 0; i < 48; i++) {
        uint64_t mask = 0;
        unsigned anchors = 0;
        int k;
        for (k = 0; k < i; k++) {
            if (k >= 4 && k <= 7)
                anchors |= 1u << (k - 4);
            else if (k >= 44)
                anchors |= 1u << (k - 40);
            else
                mask |= UINT64_C(1) << (order[k] / 4);
        }
        seed_bus(&b, 0);
        b.fail = i;
        b.poison_fail = 1;
        io.opaque = &b;
        memset(&s, 0xa5, sizeof(s));
        MUST(asr_mic_capture_facts_read_final(&io, &s), 2);
        CHECK(b.n == i + 1 && !b.mismatch && s.io_failed_offset == order[i] && s.io_error == -5);
        CHECK(s.valid_mask == mask && s.anchors_valid == anchors);
        if (!((i >= 4 && i <= 7) || i >= 44))
            CHECK(s.regs[order[i] / 4] == 0);
    }
    seed_bus(&b, 0);
    b.fail = 11;
    b.fail_rc = 7;
    io.opaque = &b;
    MUST(asr_mic_capture_facts_read_final(&io, &s), 1);
    CHECK(b.n == 12 && s.io_error == 7 && s.io_failed_offset == order[11]);
    MUST(asr_mic_capture_facts_read_final(NULL, &s), 1);
    MUST(asr_mic_capture_facts_read_final(&io, NULL), 1);
    io.read32 = NULL;
    MUST(asr_mic_capture_facts_read_final(&io, &s), 1);
    {
        unsigned k;
        for (k = 0; k < 11; k++) {
            int rc;
            seed_bus(&b, 0);
            io.opaque = &b;
            io.read32 = fake_read;
            if (k < 4)
                b.reg[k] ^= 1;
            else if (k == 4)
                b.reg[0x14 / 4] |= 0x200;
            else if (k == 5)
                b.reg[0x18 / 4] = 0x100;
            else if (k == 6)
                b.reg[0x18 / 4] = 4;
            else if (k == 7)
                b.reg[0x14 / 4] |= 0x40;
            else
                b.reg[0x14 / 4] &= ~(1u << (k == 8 ? 5 : k == 9 ? 7 : 8));
            rc = k == 6 ? 7 : k >= 8 ? 3 : 6;
            MUST(asr_mic_capture_facts_read_final(&io, &s), rc);
            CHECK(b.n == 8 && s.anchors_valid == 15 && s.io_error == 0 &&
                  s.io_failed_offset == UINT32_MAX);
        }
    }
    puts("PASS mic capture facts read order");
}
static void make_snapshot(struct asr_mic_csr_snapshot *s, unsigned mode) {
    struct bus b;
    struct asr_mic_csr_io io;
    seed_bus(&b, mode);
    io.opaque = &b;
    io.read32 = fake_read;
    MUST(asr_mic_capture_facts_read_final(&io, s), 0);
    CHECK(b.n == 48 && !b.mismatch);
}
static void snap64(struct asr_mic_csr_snapshot *s, unsigned off, uint64_t x) {
    s->regs[off / 4] = (uint32_t)x;
    s->regs[off / 4 + 1] = (uint32_t)(x >> 32);
}
static struct asr_mic_facts_expect expect(unsigned mode) {
    struct asr_mic_facts_expect e;
    memset(&e, 0, sizeof(e));
    e.id.session_id = 33;
    e.id.capture_epoch = 9;
    e.mode = mode;
    return e;
}
static void failed_final(const struct asr_mic_facts_expect *e, struct asr_mic_csr_snapshot *s,
                         int rc) {
    struct asr_mic_facts_decoded d;
    memset(&d, 0xa5, sizeof(d));
    MUST(asr_mic_capture_facts_decode_final(e, s, &d), rc);
    CHECK(d.facts.flags == 0 && d.period_proof_mask == 0);
}
static void final_decoding(void) {
    struct asr_mic_csr_snapshot s, t;
    struct asr_mic_facts_expect e;
    struct asr_mic_facts_decoded d;
    unsigned mode, k;
    uint64_t count, num, minspan, maxspan;
    for (mode = 0; mode < 2; mode++) {
        e = expect(mode);
        make_snapshot(&s, mode);
        count = mode ? 262144 : 8192;
        MUST(asr_mic_capture_facts_decode_final(&e, &s, &d), 0);
        CHECK(d.facts.flags == (1u | 2u | 4u | 32u | 64u | 128u | 256u));
        CHECK(d.facts.source_count == count && d.facts.push_count == count &&
              d.facts.axis_count == count && d.facts.ref_sample_count == count);
        CHECK(d.facts.axis_packets == (mode ? 64u : 2u) && d.facts.source_crc32 == 0x71234567 &&
              d.facts.axis_crc32 == 0x71234567);
        CHECK(d.period_proof_mask == 0 && d.facts.period.capture_epoch == 0 &&
              d.facts.cpu_crc32 == 0);
        t = s;
        t.regs[0xb0 / 4] = 100000;
        MUST(asr_mic_capture_facts_decode_final(&e, &t, &d), 0);
        num = (count - 1) * UINT64_C(100000000);
        minspan = (num + 48239) / 48240;
        maxspan = num / 47760;
        for (k = 0; k < 4; k++) {
            uint64_t span = (k == 0   ? minspan - 1
                             : k == 1 ? minspan
                             : k == 2 ? maxspan
                                      : maxspan + 1);
            t = s;
            snap64(&t, 0x88, 0);
            snap64(&t, 0x90, span);
            if (k == 1 || k == 2)
                MUST(asr_mic_capture_facts_decode_final(&e, &t, &d), 0);
            else
                failed_final(&e, &t, 10);
        }
        t = s;
        snap64(&t, 0x88, UINT64_MAX - maxspan);
        snap64(&t, 0x90, UINT64_MAX);
        MUST(asr_mic_capture_facts_decode_final(&e, &t, &d), 0);
    }
    e = expect(0);
    make_snapshot(&s, 0);
    t = s;
    t.epoch_after++;
    failed_final(&e, &t, 5);
    t = s;
    t.epoch_before++;
    t.epoch_after++;
    failed_final(&e, &t, 4);
    t = s;
    t.status_after ^= 2;
    failed_final(&e, &t, 5);
    t = s;
    t.error_after = 4;
    t.status_after ^= 2;
    failed_final(&e, &t, 7);
    MUST(asr_mic_capture_facts_decode_final(&e, &t, &d), 7);
    CHECK(d.raw_error_mask == 4 && d.facts.error_mask == 4);
    t = s;
    t.status_before |= 64;
    t.status_after |= 64;
    failed_final(&e, &t, 6);
    t = s;
    t.status_before |= 0x200;
    t.status_after |= 0x200;
    failed_final(&e, &t, 6);
    t = s;
    t.error_after = 0x100;
    failed_final(&e, &t, 6);
    t = s;
    t.status_before &= ~32u;
    t.status_after &= ~32u;
    failed_final(&e, &t, 3);
    t = s;
    t.regs[0] ^= 1;
    failed_final(&e, &t, 6);
    t = s;
    t.regs[0x20 / 4] = 1;
    failed_final(&e, &t, 6);
    t = s;
    t.regs[0x2c / 4] = 4095;
    failed_final(&e, &t, 6);
    t = s;
    t.regs[0x38 / 4] = 17;
    failed_final(&e, &t, 6);
    t = s;
    t.regs[0x3c / 4] ^= 1;
    failed_final(&e, &t, 6);
    t = s;
    t.regs[0xbc / 4] = 53;
    failed_final(&e, &t, 6);
    {
        unsigned offsets[] = {0x54, 0x5c, 0x64, 0x6c, 0x78, 0x80, 0x98};
        for (k = 0; k < sizeof(offsets) / sizeof(offsets[0]); k++) {
            t = s;
            t.regs[offsets[k] / 4] ^= 1;
            failed_final(&e, &t, 8);
        }
    }
    t = s;
    t.regs[0x84 / 4] ^= 1;
    failed_final(&e, &t, 9);
    t = s;
    t.regs[0x48 / 4] += 5;
    MUST(asr_mic_capture_facts_decode_final(&e, &t, &d), 0);
    t = s;
    t.regs[0x48 / 4] += 6;
    failed_final(&e, &t, 10);
    t = s;
    t.regs[0x4c / 4] += 65;
    t.regs[0x48 / 4] = 4 * t.regs[0x4c / 4];
    MUST(asr_mic_capture_facts_decode_final(&e, &t, &d), 0);
    t.regs[0x4c / 4]++;
    t.regs[0x48 / 4] = 4 * t.regs[0x4c / 4];
    failed_final(&e, &t, 10);
    for (k = 0; k < 2; k++) {
        uint32_t r = k ? 48240 : 47760;
        t = s;
        t.regs[0x50 / 4] = r;
        t.regs[0x4c / 4] = r * 64;
        t.regs[0x48 / 4] = r * 256;
        MUST(asr_mic_capture_facts_decode_final(&e, &t, &d), 0);
    }
    t = s;
    snap64(&t, 0xa0, UINT64_MAX - 8191);
    snap64(&t, 0xa8, UINT64_MAX);
    MUST(asr_mic_capture_facts_decode_final(&e, &t, &d), 0);
    t = s;
    t.regs[0x50 / 4] = 47759;
    failed_final(&e, &t, 10);
    t = s;
    snap64(&t, 0x90, 999);
    failed_final(&e, &t, 10);
    t = s;
    snap64(&t, 0xa8, 123);
    failed_final(&e, &t, 10);
    t = s;
    t.valid_mask ^= 1;
    failed_final(&e, &t, 1);
    t = s;
    t.anchors_valid = 254;
    failed_final(&e, &t, 1);
    t = s;
    t.io_error = -5;
    failed_final(&e, &t, 2);
    t = s;
    t.io_error = 1;
    failed_final(&e, &t, 1);
    MUST(asr_mic_capture_facts_decode_final(NULL, &s, &d), 1);
    MUST(asr_mic_capture_facts_decode_final(&e, NULL, &d), 1);
    MUST(asr_mic_capture_facts_decode_final(&e, &s, NULL), 1);
    puts("PASS mic capture facts final");
}
static void stop_result(const struct asr_mic_facts_expect *e,
                        struct asr_mic_dma_stop_diagnostics *s, int rc, unsigned reason) {
    struct asr_mic_facts_decoded d;
    memset(&d, 0xa5, sizeof(d));
    MUST(asr_mic_capture_facts_decode_stop(e, s, &d), rc);
    CHECK(d.facts.flags == 0 && d.period_proof_mask == 0 && d.reason == reason &&
          d.raw_error_mask == 0 && d.facts.error_mask == 0);
}
static void stop_decoding(void) {
    struct asr_mic_facts_expect e = expect(0);
    struct asr_mic_dma_stop_diagnostics s, t;
    struct asr_mic_facts_decoded d;
    unsigned i;
    memset(&s, 0, sizeof(s));
    s.id = e.id;
    s.valid = 1;
    s.sr = 0x9;
    s.irq_synced = 1;
    s.callbacks_synced = 1;
    MUST(asr_mic_capture_facts_decode_stop(&e, &s, &d), 0);
    CHECK(d.facts.flags == (8192u | 512u) && d.period_proof_mask == 25u &&
          d.facts.period.stop_proofs == 0);
    t = s;
    t.cr = 0x80000000u;
    t.sr |= 0x80000000u;
    MUST(asr_mic_capture_facts_decode_stop(&e, &t, &d), 0);
    t = s;
    t.id.capture_epoch++;
    stop_result(&e, &t, 4, 0);
    t = s;
    t.valid = 0;
    stop_result(&e, &t, 3, 0);
    t = s;
    t.valid = 2;
    stop_result(&e, &t, 1, 0);
    t = s;
    t.irq_synced = 2;
    stop_result(&e, &t, 1, 0);
    t = s;
    t.callbacks_synced = 2;
    stop_result(&e, &t, 1, 0);
    t = s;
    t.terminate_rc = 1;
    stop_result(&e, &t, 1, 0);
    t = s;
    t.terminate_rc = -5;
    t.sr |= 0x10;
    stop_result(&e, &t, 11, 11);
    {
        uint32_t bits[] = {0x10, 0x20, 0x40, 0x100, 0x200, 0x400};
        for (i = 0; i < sizeof(bits) / sizeof(bits[0]); i++) {
            t = s;
            t.sr |= bits[i];
            t.cr |= 1;
            stop_result(&e, &t, 11, 2);
        }
    }
    for (i = 0; i < 8; i++) {
        t = s;
        if (i == 0)
            t.cr |= 1;
        if (i == 1)
            t.cr |= 4;
        if (i == 2)
            t.sr &= ~1u;
        if (i == 3)
            t.sr &= ~8u;
        if (i == 4)
            t.sr |= 0x1000;
        if (i == 5)
            t.irq_synced = 0;
        if (i == 6)
            t.callbacks_synced = 0;
        if (i == 7)
            t.context_refs = 1;
        stop_result(&e, &t, 12, 11);
    }
    t = s;
    t.executor_refs = 1;
    stop_result(&e, &t, 12, 11);
    t = s;
    t.sr |= 0x2000;
    stop_result(&e, &t, 12, 11);
    t = s;
    t.sr |= 0x4000;
    stop_result(&e, &t, 12, 11);
    MUST(asr_mic_capture_facts_decode_stop(NULL, &s, &d), 1);
    MUST(asr_mic_capture_facts_decode_stop(&e, NULL, &d), 1);
    MUST(asr_mic_capture_facts_decode_stop(&e, &s, NULL), 1);
    puts("PASS mic capture facts stop");
}
int main(void) {
    reads();
    final_decoding();
    stop_decoding();
    puts("PASS mic capture facts ALL");
    return 0;
}
