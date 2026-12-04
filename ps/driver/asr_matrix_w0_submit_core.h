/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_MATRIX_W0_SUBMIT_CORE_H
#define ASR_MATRIX_W0_SUBMIT_CORE_H

#include "asr_matrix_w0_review.h"
#include "asr_w0_clock.h"
#include <linux/types.h>

struct asr_matrix_w0_refs {
	void *opaque[3];
};

struct asr_matrix_w0_result {
	struct asr_matrix_job_v1 descriptor;
	struct asr_w0_terminal terminal;
	__u64 generation;
};

struct asr_matrix_w0_core {
	struct asr_matrix_owner owner;
	struct asr_matrix_w0_refs refs;
	const struct asr_matrix_w0_submit_ops *bound_ops;
	void *bound_ctx;
	__u64 unread_c_generation;
	__u32 c_unread;
	__u32 quarantine_called;
};

/*
 * All provider callbacks except lock/unlock run while the caller-supplied
 * persistent owner lock is held. resolve_and_pin must
 * atomically resolve opaque handles to exact whole-buffer DMA spans, verify
 * A staged, B sealed, C private and authorized-pool containment, and retain
 * device/arena/buffer references that survive close, unbind and OFFLINE.
 * qualify_owner_pool, pool_contains, prepare_for_device, dma_drained,
 * ack_and_quiesce_irq and acquire_private_c_for_cpu return exactly 1 on
 * success. Other integer operation callbacks return zero on success.
 * resolve_and_pin
 * returns 1 when all refs are pinned, 0 only for a known clean rejection with
 * no refs acquired, and a negative value for uncertainty; partial refs on an
 * uncertain return must remain in the persistent ref object for quarantine.
 */
struct asr_matrix_w0_submit_ops {
	void (*lock)(void *ctx);
	void (*unlock)(void *ctx);
	int (*qualify_owner_pool)(void *ctx, const struct asr_matrix_w0_core *core);
	int (*resolve_and_pin)(void *ctx, const struct asr_matrix_job_v1 *request,
		struct asr_matrix_span spans[3], struct asr_matrix_w0_refs *refs);
	int (*pool_contains)(void *ctx, const struct asr_matrix_span *span);
	/* Complete A/B DMA sync and issue the backend's required write barrier. */
	int (*prepare_for_device)(void *ctx, struct asr_matrix_w0_refs *refs);
	int (*live_clock_identity)(void *ctx, __u32 *id, __u32 *build,
		__u32 *config, __u32 *abi, struct asr_w0_clock_snapshot *clock);
	/* Rechecks live registers atomically inside the backend at the START write. */
	int (*start_if_live)(void *ctx, const struct asr_matrix_job_v1 *request,
		const struct asr_matrix_dma_job *job);
	int (*wait_terminal)(void *ctx, const struct asr_matrix_dma_job *job,
		struct asr_w0_terminal *terminal);
	int (*dma_drained)(void *ctx, const struct asr_matrix_dma_job *job,
		const struct asr_w0_terminal *terminal);
	int (*ack_and_quiesce_irq)(void *ctx);
	int (*acquire_private_c_for_cpu)(void *ctx);
	/* Infallible, preallocated generation-bound publication. Keep the C lease
	 * in core->refs and release A/B refs. */
	void (*publish_c_generation)(void *ctx, struct asr_matrix_w0_refs *refs,
		__u64 generation);
	void (*quarantine_forever)(void *ctx, struct asr_matrix_w0_refs *refs);
	int (*consume_published_c)(void *ctx, struct asr_matrix_w0_refs *refs,
		__u64 generation);
};

/* A trusted owner constructor binds bound_ops/bound_ctx once before publication.
 * They are immutable; the core is zero-initialized once in permanent owner
 * storage and must never be reset after qualification. cmd/bytes are checked
 * before the exact pointer-free request is copied to stable kernel storage.
 * result is kernel memory, not a UAPI response. */
int asr_matrix_w0_dispatch(struct asr_matrix_w0_core *core,
		const struct asr_matrix_w0_submit_ops *ops, void *ctx,
		unsigned int cmd, unsigned int bytes, const void *request,
		struct asr_matrix_w0_result *result);

/* Call only after the owner has copied its generation-bound C to its consumer.
 * A failed consume keeps the owner OFFLINE and backing quarantined. */
int asr_matrix_w0_consume_c(struct asr_matrix_w0_core *core,
		const struct asr_matrix_w0_submit_ops *ops, void *ctx,
		__u64 generation);

#endif
