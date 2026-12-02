// SPDX-License-Identifier: GPL-2.0
/* Experimental FFN3 one-shot core. Caller serializes all operations.
 * No platform binding, START, detach, recovery, userspace address or mmap API. */
#ifndef ASR_W0_FIXED_SMOKE_H
#define ASR_W0_FIXED_SMOKE_H
#include "../../../../ps/driver/asr_matrix_w0_review.h"
enum { A_BYTES = 20480, B_BYTES = 122880, C_BYTES = 24576,
       ARENA_BYTES = A_BYTES + B_BYTES + C_BYTES };

struct smoke_lease {
	struct asr_matrix_owner owner;
	struct asr_matrix_dma_job job;
	unsigned char *arena;
};

/* Called with the device/module and coherent backing pinned and inputs verified.
 * Reserve for the single possible doorbell; from this point even uncertain
 * submission retains the lease. The caller must issue dma_wmb() before START. */
static inline int smoke_reserve(struct smoke_lease *s, unsigned char *arena,
				__u64 dma, const void *a, const void *b)
{
	const struct asr_matrix_job_v1 desc = {1, 2, 1, 0, 1, 2, 3, 1};
	struct asr_matrix_span spans[3] = {
		{1, dma, A_BYTES}, {2, dma + A_BYTES, B_BYTES},
		{3, dma + A_BYTES + B_BYTES, C_BYTES}
	};
	/* Both W0 DataMover address spaces decode the low 1 GiB only. */
	if (dma > 0x40000000ULL - ARENA_BYTES || !arena || !a || !b ||
	    !asr_matrix_begin(&s->owner, &desc, spans, &s->job))
		return 0;
	s->arena = arena;
	memcpy(arena, a, A_BYTES);
	memcpy(arena + A_BYTES, b, B_BYTES);
	memset(arena + A_BYTES + B_BYTES, 0xa5, C_BYTES);
	return 1;
}
#endif
