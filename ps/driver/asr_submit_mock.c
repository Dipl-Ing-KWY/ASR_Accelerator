#include "asr_submit_mock.h"

#include <limits.h>
#include <stdlib.h>
#include <string.h>

struct slot {
    uint64_t owner, size;
    uint32_t generation, maps;
    int allocated, closed, pinned, isolated, output_invalid, retired;
    enum asr_mock_role role;
};
struct asr_mock {
    struct asr_mock_caps caps;
    struct asr_mock_table table;
    struct asr_mock_work *works;
    struct slot *slots;
    struct asr_mock_job_slices job_slices;
    uint64_t allocated, sequence, job_owner;
    uint32_t job_slots[3];
    int has_job, cancel, offline;
    enum asr_mock_terminal terminal;
};

static int add64(uint64_t a, uint64_t b, uint64_t *out)
{
    if (UINT64_MAX - a < b)
        return 0;
    *out = a + b;
    return 1;
}
static int mul64(uint64_t a, uint64_t b, uint64_t *out)
{
    if (a && b > UINT64_MAX / a)
        return 0;
    *out = a * b;
    return 1;
}
static int same_work(const struct asr_mock_work *a, const struct asr_mock_work *b)
{
    return a->tx_offset == b->tx_offset && a->tx_bytes == b->tx_bytes && a->rx_bytes == b->rx_bytes &&
           a->m0 == b->m0 && a->n0 == b->n0 && a->m_valid == b->m_valid && a->n_valid == b->n_valid;
}
static int valid_table(const struct asr_mock_caps *c, const struct asr_mock_table *t)
{
    uint64_t total, area = 0, prev_end = 0;
    uint32_t i, j;
    int identity = 0;
    if (!c || !t || !c->pool_bytes || !c->staging_bytes || !c->buffer_slots || !c->max_works ||
        !c->address_alignment || (c->address_alignment & (c->address_alignment - 1)) ||
        !c->max_tx_bytes || !c->max_rx_bytes || !t->rows || !t->cols || !t->work_count ||
        t->work_count > c->max_works || !t->works)
        return 0;
    for (i = 0; i < 32; ++i)
        identity |= t->identity[i];
    if (!identity || !mul64(t->rows, t->cols, &total) || !mul64(total, 4, &total))
        return 0;
    for (i = 0; i < t->work_count; ++i) {
        const struct asr_mock_work *w = &t->works[i];
        uint64_t a, bytes, end;
        if (!w->m_valid || !w->n_valid || w->m0 >= t->rows || w->n0 >= t->cols ||
            w->m_valid > t->rows - w->m0 || w->n_valid > t->cols - w->n0 || !w->tx_bytes ||
            w->tx_bytes > c->max_tx_bytes || !w->rx_bytes || w->rx_bytes > c->max_rx_bytes ||
            w->tx_offset % c->address_alignment || w->tx_offset < prev_end ||
            !add64(w->tx_offset, w->tx_bytes, &end) || !mul64(w->m_valid, w->n_valid, &a) ||
            !mul64(a, 4, &bytes) || bytes != w->rx_bytes || !add64(area, a, &area))
            return 0;
        prev_end = end;
        for (j = 0; j < i; ++j) {
            const struct asr_mock_work *v = &t->works[j];
            if ((uint64_t)w->m0 < (uint64_t)v->m0 + v->m_valid &&
                (uint64_t)v->m0 < (uint64_t)w->m0 + w->m_valid &&
                (uint64_t)w->n0 < (uint64_t)v->n0 + v->n_valid &&
                (uint64_t)v->n0 < (uint64_t)w->n0 + w->n_valid)
                return 0;
        }
    }
    return area == total / 4;
}
struct asr_mock *asr_mock_create(const struct asr_mock_caps *caps, const struct asr_mock_table *table)
{
    struct asr_mock *m;
    if (!caps || !table || (uint64_t)table->work_count * sizeof(*table->works) > SIZE_MAX ||
        (uint64_t)caps->buffer_slots * sizeof(struct slot) > SIZE_MAX || !valid_table(caps, table))
        return NULL;
    m = calloc(1, sizeof(*m));
    if (!m)
        return NULL;
    m->works = malloc((size_t)table->work_count * sizeof(*m->works));
    m->slots = calloc(caps->buffer_slots, sizeof(*m->slots));
    if (!m->works || !m->slots) {
        asr_mock_destroy(m);
        return NULL;
    }
    m->caps = *caps;
    m->table = *table;
    memcpy(m->works, table->works, (size_t)table->work_count * sizeof(*m->works));
    m->table.works = m->works;
    return m;
}
void asr_mock_destroy(struct asr_mock *m)
{
    if (m) {
        free(m->works);
        free(m->slots);
        free(m);
    }
}
static struct slot *lookup(const struct asr_mock *m, uint64_t owner, struct asr_mock_buffer b,
                           int closed_ok)
{
    struct slot *s;
    if (!m || !owner || !b.handle || b.handle > m->caps.buffer_slots)
        return NULL;
    s = &m->slots[b.handle - 1];
    return s->allocated && s->owner == owner && s->generation == b.generation &&
                   (closed_ok || !s->closed)
               ? s
               : NULL;
}
static void reclaim(struct asr_mock *m, struct slot *s)
{
    m->allocated -= s->size;
    s->allocated = 0;
    s->size = 0;
    s->owner = 0;
    s->closed = s->pinned = s->isolated = s->output_invalid = 0;
}
enum asr_mock_status asr_mock_alloc(struct asr_mock *m, uint64_t owner, enum asr_mock_role role,
                                    uint64_t bytes, struct asr_mock_buffer *buffer)
{
    uint32_t i;
    if (!m || !owner || !bytes || !buffer ||
        (role != ASR_MOCK_TX && role != ASR_MOCK_RX && role != ASR_MOCK_OUTPUT))
        return ASR_MOCK_INVALID;
    if (m->offline)
        return ASR_MOCK_OFFLINE;
    if (bytes > m->caps.pool_bytes - m->allocated)
        return ASR_MOCK_NO_SPACE;
    for (i = 0; i < m->caps.buffer_slots; ++i) {
        struct slot *s = &m->slots[i];
        if (s->allocated || s->retired)
            continue;
        if (s->generation == UINT32_MAX) {
            s->retired = 1;
            continue;
        }
        ++s->generation;
        s->allocated = 1;
        s->owner = owner;
        s->size = bytes;
        s->role = role;
        s->output_invalid = role == ASR_MOCK_OUTPUT;
        m->allocated += bytes;
        buffer->handle = i + 1;
        buffer->generation = s->generation;
        return ASR_MOCK_OK;
    }
    return ASR_MOCK_NO_SPACE;
}
enum asr_mock_status asr_mock_map(struct asr_mock *m, uint64_t owner, struct asr_mock_buffer b)
{
    struct slot *s = lookup(m, owner, b, 0);
    if (!s || s->role == ASR_MOCK_RX)
        return ASR_MOCK_INVALID;
    if (s->maps == UINT32_MAX)
        return ASR_MOCK_NO_SPACE;
    ++s->maps;
    return ASR_MOCK_OK;
}
enum asr_mock_status asr_mock_unmap(struct asr_mock *m, uint64_t owner, struct asr_mock_buffer b)
{
    struct slot *s = lookup(m, owner, b, 1);
    if (!s || !s->maps)
        return ASR_MOCK_INVALID;
    --s->maps;
    if (s->closed && !s->maps && !s->pinned)
        reclaim(m, s);
    return ASR_MOCK_OK;
}
enum asr_mock_status asr_mock_release(struct asr_mock *m, uint64_t owner, struct asr_mock_buffer b)
{
    struct slot *s = lookup(m, owner, b, 0);
    if (!s)
        return ASR_MOCK_INVALID;
    if (s->maps || s->pinned)
        return ASR_MOCK_BUSY;
    reclaim(m, s);
    return ASR_MOCK_OK;
}
void asr_mock_close(struct asr_mock *m, uint64_t owner)
{
    uint32_t i;
    if (!m || !owner)
        return;
    if (m->has_job && m->terminal == ASR_MOCK_PENDING && m->job_owner == owner)
        m->cancel = 1;
    for (i = 0; i < m->caps.buffer_slots; ++i) {
        struct slot *s = &m->slots[i];
        if (s->allocated && s->owner == owner) {
            s->closed = 1;
            if (!s->maps && !s->pinned)
                reclaim(m, s);
        }
    }
}
static int slice_valid(const struct slot *s, const struct asr_mock_slice *v)
{
    return v->length && v->offset <= s->size && v->length <= s->size - v->offset;
}
enum asr_mock_status asr_mock_submit(struct asr_mock *m, uint64_t owner, const struct asr_mock_submit *r,
                                     struct asr_mock_token *token)
{
    struct slot *s[3];
    uint64_t output, staging, end, max_rx = 0;
    uint32_t i;
    if (!m || !owner || !r || !token)
        return ASR_MOCK_INVALID;
    if (m->offline)
        return ASR_MOCK_OFFLINE;
    if (m->has_job && m->terminal == ASR_MOCK_PENDING)
        return ASR_MOCK_BUSY;
    if (m->sequence == UINT64_MAX)
        return ASR_MOCK_NO_SPACE;
    if (memcmp(r->identity, m->table.identity, 32) || r->work_count != m->table.work_count || !r->works)
        return ASR_MOCK_INVALID;
    for (i = 0; i < r->work_count; ++i) {
        if (!same_work(&r->works[i], &m->works[i]))
            return ASR_MOCK_INVALID;
        if (m->works[i].rx_bytes > max_rx)
            max_rx = m->works[i].rx_bytes;
    }
    s[0] = lookup(m, owner, r->tx.buffer, 0);
    s[1] = lookup(m, owner, r->rx.buffer, 0);
    s[2] = lookup(m, owner, r->output.buffer, 0);
    if (!s[0] || !s[1] || !s[2] || s[0] == s[1] || s[0] == s[2] || s[1] == s[2] ||
        s[0]->role != ASR_MOCK_TX || s[1]->role != ASR_MOCK_RX || s[2]->role != ASR_MOCK_OUTPUT ||
        s[0]->pinned || s[1]->pinned || s[2]->pinned || !slice_valid(s[0], &r->tx) ||
        !slice_valid(s[1], &r->rx) || !slice_valid(s[2], &r->output) ||
        r->tx.offset % m->caps.address_alignment || r->rx.offset % m->caps.address_alignment ||
        r->output.offset % 4 || !mul64(m->table.rows, m->table.cols, &output) ||
        !mul64(output, 4, &output) || r->output.length != output || r->rx.length < max_rx ||
        !add64(m->works[r->work_count - 1].tx_offset, m->works[r->work_count - 1].tx_bytes, &end) ||
        r->tx.length < end || !add64(r->tx.length, r->rx.length, &staging) ||
        !add64(staging, r->output.length, &staging) || staging > m->caps.staging_bytes)
        return ASR_MOCK_INVALID;
    for (i = 0; i < 3; ++i) {
        s[i]->pinned = 1;
        m->job_slots[i] = (uint32_t)(s[i] - m->slots);
    }
    m->job_slices = (struct asr_mock_job_slices){r->tx, r->rx, r->output};
    s[2]->output_invalid = 1;
    m->job_owner = owner;
    m->cancel = 0;
    m->terminal = ASR_MOCK_PENDING;
    m->has_job = 1;
    token->sequence = ++m->sequence;
    return ASR_MOCK_OK;
}
static int job_matches(const struct asr_mock *m, uint64_t owner, struct asr_mock_token t)
{
    return m && m->has_job && owner && owner == m->job_owner && t.sequence == m->sequence;
}
enum asr_mock_status asr_mock_job_work(const struct asr_mock *m, uint64_t owner, struct asr_mock_token t,
                                       uint32_t index, struct asr_mock_work *work)
{
    if (!job_matches(m, owner, t) || !work || index >= m->table.work_count)
        return ASR_MOCK_INVALID;
    *work = m->works[index];
    return ASR_MOCK_OK;
}
enum asr_mock_status asr_mock_job_slices(const struct asr_mock *m, uint64_t owner,
                                         struct asr_mock_token t, struct asr_mock_job_slices *slices)
{
    if (!job_matches(m, owner, t) || !slices)
        return ASR_MOCK_INVALID;
    *slices = m->job_slices;
    return ASR_MOCK_OK;
}
enum asr_mock_status asr_mock_wait(struct asr_mock *m, uint64_t owner, struct asr_mock_token t,
                                   enum asr_mock_terminal *terminal)
{
    if (!job_matches(m, owner, t) || !terminal)
        return ASR_MOCK_INVALID;
    *terminal = m->terminal;
    /* Historical observation never republishes a closed or reused allocation. */
    if (m->terminal == ASR_MOCK_SUCCESS) {
        struct slot *s = &m->slots[m->job_slots[2]];
        if (s->allocated && !s->closed && s->owner == owner &&
            s->generation == m->job_slices.output.buffer.generation)
            s->output_invalid = 0;
    }
    return m->terminal == ASR_MOCK_PENDING ? ASR_MOCK_WAIT_EXPIRED : ASR_MOCK_OK;
}
enum asr_mock_status asr_mock_cancel(struct asr_mock *m, uint64_t owner, struct asr_mock_token t)
{
    if (!job_matches(m, owner, t))
        return ASR_MOCK_INVALID;
    if (m->terminal == ASR_MOCK_PENDING)
        m->cancel = 1;
    return ASR_MOCK_OK;
}
enum asr_mock_status asr_mock_complete(struct asr_mock *m, struct asr_mock_token t,
                                       enum asr_mock_terminal fact)
{
    uint32_t i;
    if (!m || !m->has_job || t.sequence != m->sequence ||
        (fact != ASR_MOCK_SUCCESS && fact != ASR_MOCK_FAILED && fact != ASR_MOCK_ISOLATED))
        return ASR_MOCK_INVALID;
    if (m->terminal != ASR_MOCK_PENDING)
        return ASR_MOCK_OK;
    m->terminal = fact == ASR_MOCK_SUCCESS && m->cancel ? ASR_MOCK_CANCELLED : fact;
    if (m->terminal == ASR_MOCK_ISOLATED)
        m->offline = 1;
    for (i = 0; i < 3; ++i) {
        struct slot *s = &m->slots[m->job_slots[i]];
        if (m->terminal == ASR_MOCK_ISOLATED)
            s->isolated = 1;
        else {
            s->pinned = 0;
            if (s->closed && !s->maps)
                reclaim(m, s);
        }
    }
    return ASR_MOCK_OK;
}
enum asr_mock_status asr_mock_cpu_access(const struct asr_mock *m, uint64_t owner,
                                         struct asr_mock_buffer b, int write)
{
    const struct slot *s = lookup(m, owner, b, 0);
    if (!s || (write != 0 && write != 1))
        return ASR_MOCK_INVALID;
    if (!s->maps || s->role == ASR_MOCK_RX || (s->role == ASR_MOCK_OUTPUT && write))
        return ASR_MOCK_INVALID;
    if (s->pinned || (s->role == ASR_MOCK_OUTPUT && s->output_invalid))
        return ASR_MOCK_BUSY;
    return ASR_MOCK_OK;
}
void asr_mock_get_stats(const struct asr_mock *m, struct asr_mock_stats *stats)
{
    uint32_t i;
    if (!stats)
        return;
    memset(stats, 0, sizeof(*stats));
    if (!m)
        return;
    stats->allocated_bytes = m->allocated;
    for (i = 0; i < m->caps.buffer_slots; ++i) {
        const struct slot *s = &m->slots[i];
        if (!s->allocated)
            continue;
        ++stats->allocated_buffers;
        stats->mapping_refs += s->maps;
        if (s->pinned)
            ++stats->pinned_buffers;
        if (s->isolated)
            ++stats->isolated_buffers;
    }
}
