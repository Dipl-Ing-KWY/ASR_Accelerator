#ifndef ASR_MATRIX_SUBMIT_V1_H
#define ASR_MATRIX_SUBMIT_V1_H
#include "../include/asr_matrix_job_v1.h"

/* Called under the device submit lock. Spans come from that device's DMA API,
 * after lookup by fd/handle; only the selected node's sealed B is passed here.
 * DMA map refs stay pinned in BUSY and OFFLINE, including close/remove paths. */
struct asr_matrix_span { __u32 handle; __u64 dma, capacity; };
struct asr_matrix_dma_job {
    __u32 a, b, c, za, node;
    __u64 generation;
};
enum asr_matrix_owner_state { ASR_MATRIX_IDLE, ASR_MATRIX_BUSY, ASR_MATRIX_OFFLINE };
struct asr_matrix_owner {
    enum asr_matrix_owner_state state;
    __u64 last_generation;
};
static inline int asr_matrix_begin(struct asr_matrix_owner *owner,
        const struct asr_matrix_job_v1 *d, const struct asr_matrix_span span[3],
        struct asr_matrix_dma_job *out)
{
    const __u32 k = d->node == 1 ? 2432u : 640u;
    const __u32 need[3] = {32u*k, 192u*k, 24576u};
    const __u32 handles[3] = {d->a_handle, d->b_handle, d->c_handle};
    const __u64 generation = ((__u64)d->generation_hi << 32) | d->generation_lo;
    unsigned i, j;
    if (owner->state != ASR_MATRIX_IDLE || generation <= owner->last_generation ||
        d->abi != 1 || (d->node != 1 && d->node != 2) || d->za > 255)
        return 0;
    for (i=0; i<3; ++i) {
        if (!handles[i] || handles[i] != span[i].handle || span[i].capacity < need[i] ||
            (span[i].dma & 7) || span[i].dma > (1ULL<<32)-need[i])
            return 0;
        for (j=0; j<i; ++j)
            if (handles[i] == handles[j] || (span[i].dma < span[j].dma+need[j] &&
                                            span[j].dma < span[i].dma+need[i]))
                return 0;
    }
    out->a=(__u32)span[0].dma; out->b=(__u32)span[1].dma; out->c=(__u32)span[2].dma;
    out->generation=generation; out->za=d->za; out->node=d->node;
    owner->last_generation=generation; owner->state=ASR_MATRIX_BUSY;
    return 1;
}
/* A missing terminal/IRQ witness after START is permanent quarantine. */
static inline int asr_matrix_retire(struct asr_matrix_owner *owner, __u64 generation,
                                    int done_ok, int irq_exited, __u32 c_bytes)
{
    if (owner->state != ASR_MATRIX_BUSY)
        return 0;
    if (!done_ok || !irq_exited || generation != owner->last_generation || c_bytes != 24576u) {
        owner->state=ASR_MATRIX_OFFLINE;
        return 0;
    }
    owner->state=ASR_MATRIX_IDLE;
    return 1;
}
#endif
