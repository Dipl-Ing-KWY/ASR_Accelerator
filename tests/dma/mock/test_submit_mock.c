#include "asr_submit_mock.h"
#include "fixtures.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(x)                                                               \
  do {                                                                         \
    if (!(x)) {                                                                \
      fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #x);             \
      exit(1);                                                                 \
    }                                                                          \
  } while (0)
#define OK(x) CHECK((x) == ASR_MOCK_OK)
#define BAD(x) CHECK((x) != ASR_MOCK_OK)
#define COUNT(a) ((uint32_t)(sizeof(a) / sizeof((a)[0])))

static const struct asr_mock_caps caps = {
    10000000,       PROFILE_STAGING, 16, PROFILE_MAX_WORKS, PROFILE_ALIGN,
    PROFILE_MAX_TX, PROFILE_MAX_RX};
static struct asr_mock_table table(const struct asr_mock_work *w, uint32_t n,
                                   uint32_t rows, uint32_t cols) {
  struct asr_mock_table t = {{1}, rows, cols, n, w};
  return t;
}
static struct asr_mock_buffer alloc(struct asr_mock *m, enum asr_mock_role role,
                                    uint64_t n) {
  struct asr_mock_buffer b = {0, 0};
  OK(asr_mock_alloc(m, 1, role, n, &b));
  return b;
}
static struct asr_mock_submit request(struct asr_mock_table t,
                                      struct asr_mock_buffer a,
                                      struct asr_mock_buffer b,
                                      struct asr_mock_buffer c, uint64_t tx,
                                      uint64_t rx) {
  struct asr_mock_submit r = {
      {0}, 0, NULL, {{0, 0}, 0, 0}, {{0, 0}, 0, 0}, {{0, 0}, 0, 0}};
  memcpy(r.identity, t.identity, sizeof r.identity);
  r.work_count = t.work_count;
  r.works = t.works;
  r.tx.buffer = a;
  r.tx.length = tx;
  r.rx.buffer = b;
  r.rx.length = rx;
  r.output.buffer = c;
  r.output.length = (uint64_t)t.rows * t.cols * 4;
  return r;
}
static void unchanged(struct asr_mock *m, struct asr_mock_submit *r) {
  struct asr_mock_stats a, b;
  struct asr_mock_token tok = {UINT64_C(0x12345678)};
  asr_mock_get_stats(m, &a);
  BAD(asr_mock_submit(m, 1, r, &tok));
  asr_mock_get_stats(m, &b);
  CHECK(tok.sequence == UINT64_C(0x12345678));
  CHECK(a.allocated_bytes == b.allocated_bytes &&
        a.allocated_buffers == b.allocated_buffers &&
        a.mapping_refs == b.mapping_refs &&
        a.pinned_buffers == b.pinned_buffers &&
        a.isolated_buffers == b.isolated_buffers);
}
static void real_fixture(const struct asr_mock_work *w, uint32_t n,
                         uint32_t rows, uint32_t cols, uint64_t tx, uint64_t rx,
                         const unsigned char *identity) {
  struct asr_mock_table t = table(w, n, rows, cols);
  struct asr_mock *m;
  memcpy(t.identity, identity, 32);
  m = asr_mock_create(&caps, &t);
  struct asr_mock_buffer a, b, c;
  struct asr_mock_submit r;
  struct asr_mock_token token;
  struct asr_mock_work got;
  enum asr_mock_terminal term;
  uint32_t i;
  CHECK(m != NULL);
  a = alloc(m, ASR_MOCK_TX, tx);
  b = alloc(m, ASR_MOCK_RX, rx);
  c = alloc(m, ASR_MOCK_OUTPUT, (uint64_t)rows * cols * 4);
  r = request(t, a, b, c, tx, rx);
  OK(asr_mock_map(m, 1, a));
  OK(asr_mock_map(m, 1, c));
  BAD(asr_mock_map(m, 1, b));
  OK(asr_mock_cpu_access(m, 1, a, 1));
  CHECK(asr_mock_cpu_access(m, 1, c, 0) == ASR_MOCK_BUSY);
  CHECK(asr_mock_cpu_access(m, 1, c, 1) == ASR_MOCK_INVALID);
  OK(asr_mock_submit(m, 1, &r, &token));
  for (i = 0; i < n; i++) {
    OK(asr_mock_job_work(m, 1, token, i, &got));
    CHECK(got.tx_offset == w[i].tx_offset && got.tx_bytes == w[i].tx_bytes &&
          got.rx_bytes == w[i].rx_bytes && got.m0 == w[i].m0 &&
          got.n0 == w[i].n0 && got.m_valid == w[i].m_valid &&
          got.n_valid == w[i].n_valid);
  }
  CHECK(asr_mock_wait(m, 1, token, &term) == ASR_MOCK_WAIT_EXPIRED);
  CHECK(asr_mock_cpu_access(m, 1, a, 1) == ASR_MOCK_BUSY);
  CHECK(asr_mock_release(m, 1, b) == ASR_MOCK_BUSY);
  unchanged(m, &r);
  OK(asr_mock_complete(m, token, ASR_MOCK_SUCCESS));
  CHECK(asr_mock_cpu_access(m, 1, c, 0) == ASR_MOCK_BUSY);
  OK(asr_mock_wait(m, 1, token, &term));
  CHECK(term == ASR_MOCK_SUCCESS);
  OK(asr_mock_cpu_access(m, 1, c, 0));
  CHECK(asr_mock_cpu_access(m, 1, c, 1) == ASR_MOCK_INVALID);
  OK(asr_mock_unmap(m, 1, a));
  OK(asr_mock_unmap(m, 1, c));
  OK(asr_mock_release(m, 1, a));
  OK(asr_mock_release(m, 1, b));
  OK(asr_mock_release(m, 1, c));
  asr_mock_destroy(m);
}
static void negatives(void) {
  struct asr_mock_work w[2] = {{0, 8, 8, 0, 0, 1, 2}, {8, 8, 8, 1, 0, 1, 2}},
                       x[2];
  struct asr_mock_table t = table(w, 2, 2, 2), bad;
  struct asr_mock_caps cp;
  struct asr_mock *m;
  struct asr_mock_buffer a, b, c, old;
  struct asr_mock_submit r, q;
  struct asr_mock_token tok, oldtok;
  struct asr_mock_work got;
  struct asr_mock_job_slices slices;
  enum asr_mock_terminal term;
  struct asr_mock_stats stats;
#define BAD_TABLE(edit)                                                        \
  do {                                                                         \
    memcpy(x, w, sizeof x);                                                    \
    bad = t;                                                                   \
    bad.works = x;                                                             \
    edit;                                                                      \
    CHECK(asr_mock_create(&caps, &bad) == NULL);                               \
  } while (0)
  BAD_TABLE(x[1].m0 = 0);
  BAD_TABLE(x[1].m_valid = 0);
  BAD_TABLE(x[1].m0 = UINT32_MAX);
  BAD_TABLE(x[1].rx_bytes = 4);
  BAD_TABLE(x[1].tx_offset = 0);
  BAD_TABLE(x[1].tx_offset = UINT64_MAX - 7);
  BAD_TABLE(x[1].tx_offset = 9);
  BAD_TABLE(x[0].tx_bytes = 0);
  BAD_TABLE(memset(bad.identity, 0, 32));
  cp = caps;
  cp.address_alignment = 3;
  CHECK(asr_mock_create(&cp, &t) == NULL);
  cp = caps;
  cp.max_tx_bytes = 0;
  CHECK(asr_mock_create(&cp, &t) == NULL);
  cp = caps;
  cp.staging_bytes = 0;
  CHECK(asr_mock_create(&cp, &t) == NULL);
  m = asr_mock_create(&caps, &t);
  CHECK(m);
  memcpy(x, w, sizeof x);
  w[0].tx_bytes = 7; /* create must retain the original table */
  a = alloc(m, ASR_MOCK_TX, 32);
  b = alloc(m, ASR_MOCK_RX, 16);
  c = alloc(m, ASR_MOCK_OUTPUT, 24);
  r = request(t, a, b, c, 16, 8);
  r.output.offset = 4;
  r.works = x;
  q = r;
  q.identity[0] ^= 1;
  unchanged(m, &q);
  q = r;
  q.work_count = 1;
  unchanged(m, &q);
  x[0].n_valid = 1;
  q = r;
  q.works = x;
  unchanged(m, &q);
  x[0].n_valid = 2;
  q = r;
  q.rx.buffer = a;
  unchanged(m, &q);
  q = r;
  q.tx.buffer = b;
  q.rx.buffer = a;
  unchanged(m, &q);
  q = r;
  q.tx.offset = 1;
  unchanged(m, &q);
  q = r;
  q.rx.offset = 1;
  unchanged(m, &q);
  q = r;
  q.output.offset = 1;
  unchanged(m, &q);
  q = r;
  q.tx.offset = UINT64_MAX - 7;
  unchanged(m, &q);
  q = r;
  q.tx.length = 15;
  unchanged(m, &q);
  q = r;
  q.rx.length = 7;
  unchanged(m, &q);
  q = r;
  q.output.length = 12;
  unchanged(m, &q);
  BAD(asr_mock_map(m, 2, a));
  BAD(asr_mock_release(m, 2, a));
  BAD(asr_mock_cpu_access(m, 1, a, 0));
  OK(asr_mock_map(m, 1, a));
  OK(asr_mock_map(m, 1, c));
  OK(asr_mock_submit(m, 1, &r, &tok));
  x[0].tx_bytes = 7;
  r.tx.offset = 8;
  r.rx.length = 1;
  r.output.offset = 0;
  OK(asr_mock_job_work(m, 1, tok, 0, &got));
  CHECK(got.tx_bytes == 8);
  OK(asr_mock_job_slices(m, 1, tok, &slices));
  CHECK(slices.tx.buffer.handle == a.handle && slices.tx.offset == 0 &&
        slices.tx.length == 16 && slices.rx.buffer.handle == b.handle &&
        slices.rx.offset == 0 && slices.rx.length == 8 &&
        slices.output.buffer.handle == c.handle && slices.output.offset == 4 &&
        slices.output.length == 16);
  BAD(asr_mock_job_slices(m, 2, tok, &slices));
  x[0].tx_bytes = 8;
  r.tx.offset = 0;
  r.rx.length = 8;
  r.output.offset = 4;
  BAD(asr_mock_wait(m, 2, tok, &term));
  OK(asr_mock_cancel(m, 1, tok));
  OK(asr_mock_complete(m, tok, ASR_MOCK_SUCCESS));
  OK(asr_mock_wait(m, 1, tok, &term));
  CHECK(term == ASR_MOCK_CANCELLED);
  CHECK(asr_mock_cpu_access(m, 1, c, 0) == ASR_MOCK_BUSY);
  oldtok = tok;
  OK(asr_mock_submit(m, 1, &r, &tok));
  BAD(asr_mock_wait(m, 1, oldtok, &term));
  BAD(asr_mock_job_slices(m, 1, oldtok, &slices));
  OK(asr_mock_cancel(m, 1, tok));
  OK(asr_mock_complete(m, tok, ASR_MOCK_FAILED));
  OK(asr_mock_wait(m, 1, tok, &term));
  CHECK(term == ASR_MOCK_FAILED);
  CHECK(asr_mock_cpu_access(m, 1, c, 0) == ASR_MOCK_BUSY);
  OK(asr_mock_unmap(m, 1, a));
  OK(asr_mock_release(m, 1, a));
  old = a;
  a = alloc(m, ASR_MOCK_TX, 32);
  CHECK(a.handle != old.handle || a.generation != old.generation);
  BAD(asr_mock_map(m, 1, old));
  r.tx.buffer = a;
  OK(asr_mock_submit(m, 1, &r, &tok));
  asr_mock_close(m, 1);
  BAD(asr_mock_map(m, 1, a));
  OK(asr_mock_complete(m, tok, ASR_MOCK_SUCCESS));
  CHECK(asr_mock_cpu_access(m, 1, c, 0) == ASR_MOCK_INVALID);
  asr_mock_get_stats(m, &stats);
  CHECK(stats.mapping_refs == 1);
  OK(asr_mock_unmap(m, 1, c));
  asr_mock_get_stats(m, &stats);
  CHECK(stats.allocated_buffers == 0);
  asr_mock_destroy(m);
}
static void output_generation(void) {
  struct asr_mock_work w = {0, 8, 4, 0, 0, 1, 1};
  struct asr_mock_table t = table(&w, 1, 1, 1);
  struct asr_mock *m = asr_mock_create(&caps, &t);
  struct asr_mock_buffer a, b, c, fresh, other;
  struct asr_mock_submit r;
  struct asr_mock_token tok, old;
  enum asr_mock_terminal term;
  CHECK(m);
  a = alloc(m, ASR_MOCK_TX, 8);
  b = alloc(m, ASR_MOCK_RX, 8);
  c = alloc(m, ASR_MOCK_OUTPUT, 4);
  r = request(t, a, b, c, 8, 8);
  OK(asr_mock_submit(m, 1, &r, &tok));
  OK(asr_mock_complete(m, tok, ASR_MOCK_SUCCESS));
  old = tok;
  OK(asr_mock_release(m, 1, c));
  fresh = alloc(m, ASR_MOCK_OUTPUT, 4);
  CHECK(fresh.handle == c.handle && fresh.generation != c.generation);
  OK(asr_mock_map(m, 1, fresh));
  OK(asr_mock_wait(m, 1, old, &term));
  CHECK(term == ASR_MOCK_SUCCESS);
  CHECK(asr_mock_cpu_access(m, 1, fresh, 0) == ASR_MOCK_BUSY);
  r.output.buffer = fresh;
  OK(asr_mock_submit(m, 1, &r, &tok));
  OK(asr_mock_complete(m, tok, ASR_MOCK_SUCCESS));
  OK(asr_mock_wait(m, 1, tok, &term));
  OK(asr_mock_cpu_access(m, 1, fresh, 0));
  other = alloc(m, ASR_MOCK_OUTPUT, 4);
  OK(asr_mock_map(m, 1, other));
  r.output.buffer = other;
  OK(asr_mock_submit(m, 1, &r, &tok));
  OK(asr_mock_cpu_access(m, 1, fresh, 0));
  CHECK(asr_mock_cpu_access(m, 1, other, 0) == ASR_MOCK_BUSY);
  OK(asr_mock_complete(m, tok, ASR_MOCK_SUCCESS));
  OK(asr_mock_wait(m, 1, tok, &term));
  OK(asr_mock_cpu_access(m, 1, other, 0));
  asr_mock_destroy(m);
}
static void capacity_boundaries(void) {
  struct asr_mock_work work = {0, 8, 4, 0, 0, 1, 1};
  struct asr_mock_table t = table(&work, 1, 1, 1);
  struct asr_mock_caps cp = caps;
  struct asr_mock *m;
  struct asr_mock_buffer tx, rx, out, extra = {77, 88}, wrong;
  struct asr_mock_submit r;
  struct asr_mock_token tok, old;
  struct asr_mock_stats before, after;
  enum asr_mock_terminal terminal;
  cp.pool_bytes = 20;
  cp.staging_bytes = 20;
  m = asr_mock_create(&cp, &t);
  CHECK(m);
  tx = alloc(m, ASR_MOCK_TX, 8);
  rx = alloc(m, ASR_MOCK_RX, 8);
  out = alloc(m, ASR_MOCK_OUTPUT, 4);
  asr_mock_get_stats(m, &before);
  CHECK(asr_mock_alloc(m, 1, ASR_MOCK_TX, 1, &extra) == ASR_MOCK_NO_SPACE);
  CHECK(extra.handle == 77 && extra.generation == 88);
  asr_mock_get_stats(m, &after);
  CHECK(before.allocated_bytes == 20 && after.allocated_bytes == 20 &&
        before.allocated_buffers == after.allocated_buffers);
  r = request(t, tx, rx, out, 8, 8);
  wrong = tx;
  ++wrong.generation;
  r.tx.buffer = wrong;
  unchanged(m, &r);
  r.tx.buffer = tx;
  OK(asr_mock_submit(m, 1, &r, &tok));
  CHECK(asr_mock_submit(m, 1, &r, &old) == ASR_MOCK_BUSY);
  OK(asr_mock_complete(m, tok, ASR_MOCK_SUCCESS));
  OK(asr_mock_complete(m, tok, ASR_MOCK_FAILED));
  OK(asr_mock_wait(m, 1, tok, &terminal));
  CHECK(terminal == ASR_MOCK_SUCCESS);
  old = tok;
  OK(asr_mock_submit(m, 1, &r, &tok));
  CHECK(asr_mock_complete(m, old, ASR_MOCK_FAILED) == ASR_MOCK_INVALID);
  CHECK(asr_mock_wait(m, 1, tok, &terminal) == ASR_MOCK_WAIT_EXPIRED);
  OK(asr_mock_complete(m, tok, ASR_MOCK_SUCCESS));
  asr_mock_destroy(m);
  cp.pool_bytes = 21;
  m = asr_mock_create(&cp, &t);
  CHECK(m);
  tx = alloc(m, ASR_MOCK_TX, 9);
  rx = alloc(m, ASR_MOCK_RX, 8);
  out = alloc(m, ASR_MOCK_OUTPUT, 4);
  r = request(t, tx, rx, out, 9, 8);
  unchanged(m, &r); /* staging is exactly one byte above the cap */
  r.tx.length = 8;
  OK(asr_mock_submit(m, 1, &r, &tok));
  OK(asr_mock_complete(m, tok, ASR_MOCK_SUCCESS));
  asr_mock_destroy(m);
}
static void isolated(void) {
  struct asr_mock_work w = {0, 8, 4, 0, 0, 1, 1};
  struct asr_mock_table t = table(&w, 1, 1, 1);
  struct asr_mock *m = asr_mock_create(&caps, &t);
  struct asr_mock_buffer a, b, c;
  struct asr_mock_submit r;
  struct asr_mock_token tok;
  struct asr_mock_stats s;
  enum asr_mock_terminal term;
  CHECK(m);
  a = alloc(m, ASR_MOCK_TX, 8);
  b = alloc(m, ASR_MOCK_RX, 8);
  c = alloc(m, ASR_MOCK_OUTPUT, 4);
  r = request(t, a, b, c, 8, 8);
  OK(asr_mock_map(m, 1, c));
  OK(asr_mock_submit(m, 1, &r, &tok));
  OK(asr_mock_cancel(m, 1, tok));
  OK(asr_mock_complete(m, tok, ASR_MOCK_ISOLATED));
  OK(asr_mock_wait(m, 1, tok, &term));
  CHECK(term == ASR_MOCK_ISOLATED);
  asr_mock_get_stats(m, &s);
  CHECK(s.pinned_buffers == 3 && s.isolated_buffers == 3);
  CHECK(asr_mock_cpu_access(m, 1, c, 0) == ASR_MOCK_BUSY);
  CHECK(asr_mock_release(m, 1, b) == ASR_MOCK_BUSY);
  CHECK(asr_mock_submit(m, 1, &r, &tok) == ASR_MOCK_OFFLINE);
  asr_mock_destroy(m);
}
int main(void) {
  real_fixture(fixture_out, COUNT(fixture_out), OUT_ROWS, OUT_COLS, OUT_TX,
               OUT_RX, identity_out);
  real_fixture(fixture_ffn3, COUNT(fixture_ffn3), FFN3_ROWS, FFN3_COLS, FFN3_TX,
               FFN3_RX, identity_ffn3);
  negatives();
  output_generation();
  capacity_boundaries();
  isolated();
  puts("PASS submit/registry: real schedules, negative validation, lifecycle, "
       "isolation");
  return 0;
}
