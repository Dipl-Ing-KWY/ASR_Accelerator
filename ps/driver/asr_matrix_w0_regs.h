/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_MATRIX_W0_REGS_H
#define ASR_MATRIX_W0_REGS_H

#include "asr_matrix_w0_backing.h"
#include "asr_matrix_w0_submit_core.h"
#include "asr_matrix_w0_regmap.h"

/*
 * Injected register/OS hooks. read32/write32 use byte offsets from
 * asr_matrix_w0_regmap.h and return zero on success. clock_snapshot obtains
 * the current PS clock witness; wait_irq returns zero after a bounded wait;
 * irq_asserted returns exactly one when the shared line is asserted;
 * synchronize_irq returns exactly one only after the actual OS handler has
 * exited. validate_tokens must revalidate this job's pinned opaque handles,
 * their owner/generation binding, and the permanent owner identity. It must
 * not acquire the submission lock (all core callbacks run under that lock).
 *
 * These hooks deliberately do not provide MMIO mapping, IRQ registration,
 * allocation, or a live default backend. This module is an offline-testable
 * transaction implementation only; a trusted permanent Linux provider must
 * supply every hook before it can be connected to the submit core.
 */
struct asr_matrix_w0_regs_io {
	void *ctx;
	int (*read32)(void *ctx, __u32 offset, __u32 *value);
	int (*write32)(void *ctx, __u32 offset, __u32 value);
	int (*clock_snapshot)(void *ctx, struct asr_w0_clock_snapshot *snapshot);
	int (*wait_irq)(void *ctx);
	int (*irq_asserted)(void *ctx);
	int (*synchronize_irq)(void *ctx);
	int (*validate_tokens)(void *ctx,
		const struct asr_matrix_job_v1 *request,
		const struct asr_matrix_dma_job *job);
};

enum asr_matrix_w0_regs_state {
	ASR_W0_REGS_UNBOUND = 0,
	ASR_W0_REGS_IDLE,
	ASR_W0_REGS_STARTED,
	ASR_W0_REGS_TERMINAL,
	ASR_W0_REGS_ACKED,
	ASR_W0_REGS_FAULT
};

/* Permanent owner storage. Initialize once before publication; never reset
 * while any DMA/backing reference may exist. All methods except init execute
 * under the persistent submit serialization lock. */
struct asr_matrix_w0_regs {
	struct asr_matrix_w0_regs_io io;
	const struct asr_matrix_w0_backing_lease *lease;
	const void *permanent_owner_identity;
	enum asr_matrix_w0_regs_state state;
	struct asr_matrix_job_v1 request;
	struct asr_matrix_dma_job job;
	struct asr_w0_terminal terminal;
	__u64 last_generation;
};

/* No MMIO or allocation. Returns 1 only for complete injected hooks and a
 * currently sealed, qualified permanent backing lease. */
int asr_matrix_w0_regs_init(struct asr_matrix_w0_regs *provider,
		const struct asr_matrix_w0_regs_io *io,
		const struct asr_matrix_w0_backing_lease *lease,
		const void *permanent_owner_identity);

/* Signatures match the corresponding submission-core callbacks. */
int asr_matrix_w0_regs_start_if_live(void *ctx,
		const struct asr_matrix_job_v1 *request,
		const struct asr_matrix_dma_job *job);
int asr_matrix_w0_regs_wait_terminal(void *ctx,
		const struct asr_matrix_dma_job *job,
		struct asr_w0_terminal *terminal);
int asr_matrix_w0_regs_ack_and_quiesce_irq(void *ctx);

#endif
