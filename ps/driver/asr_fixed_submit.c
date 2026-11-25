// SPDX-License-Identifier: GPL-2.0
/* Fixed-profile staging only: no DMA programming or hardware submission. */
#include "asr_staging_internal.h"
#include <linux/dma-mapping.h>
#include <linux/limits.h>
#include <linux/mm.h>
#include <linux/slab.h>
#include <linux/uaccess.h>

struct asr_fixed_work {
	u32 tx_offset, tx_bytes, rx_bytes, m0, n0, m_valid, n_valid;
};
struct asr_fixed_projection {
	u32 projection_id, tx_bytes, rx_bytes, aggregate_bytes;
	u8 sha256[32];
	const struct asr_fixed_work *works;
	unsigned int work_count;
};
#include "asr_kernel_projection_tables.inc"

struct asr_fixed_job {
	struct asr_file *owner;
	const struct asr_fixed_projection *projection;
	struct asr_buffer *tx, *rx, *aggregate;
	void *snapshot;
	dma_addr_t snapshot_dma;
	size_t snapshot_bytes;
	u64 token;
	bool published;
};

static void asr_fixed_drop_locked(struct asr_staging *s)
{
	struct asr_fixed_job *job = s->job;

	if (!job)
		return;
	s->job = NULL;
	job->tx->pins--;
	job->rx->pins--;
	job->aggregate->pins--;
	s->used_bytes -= job->snapshot_bytes;
	dma_free_coherent(s->dma_dev, job->snapshot_bytes, job->snapshot,
			  job->snapshot_dma);
	kfree(job);
}

void asr_fixed_close_locked(struct asr_file *ctx)
{
	if (ctx->stage->job && ctx->stage->job->owner == ctx)
		asr_fixed_drop_locked(ctx->stage);
}

long asr_discard_fixed_locked(struct asr_file *ctx,
			      const struct asr_staging_discard *req)
{
	struct asr_fixed_job *job = ctx->stage->job;

	if (!job || !job->published || job->owner != ctx ||
	    !req->token || job->token != req->token)
		return -ESTALE;
	asr_fixed_drop_locked(ctx->stage);
	return 0;
}

static struct asr_buffer *asr_fixed_ref(struct asr_file *ctx,
					 const struct asr_staging_ref *ref)
{
	if (!ref->handle || ref->handle > INT_MAX || ref->generation != 1)
		return NULL;
	return xa_load(&ctx->buffers, (unsigned long)ref->handle);
}

long asr_submit_fixed(struct asr_file *ctx, struct asr_staging_submit *req,
		      void __user *up)
{
	struct asr_staging *s = ctx->stage;
	const struct asr_fixed_projection *p = NULL;
	struct asr_buffer *tx, *rx, *aggregate;
	struct asr_fixed_job *job;
	unsigned int i, j;
	u8 za = 0;
	long ret = 0;

	mutex_lock(&s->lock);
	if (s->removed) {
		ret = -ENODEV;
		goto out;
	}
	if (s->job) {
		ret = -EBUSY;
		goto out;
	}
	for (i = 0; i < ARRAY_SIZE(asr_fixed_projections); i++)
		if (asr_fixed_projections[i].projection_id == req->projection_id &&
		    !memcmp(asr_fixed_projections[i].sha256, req->schedule_sha256, 32)) {
			p = &asr_fixed_projections[i];
			break;
		}
	if (!p) {
		ret = -EINVAL;
		goto out;
	}
	tx = asr_fixed_ref(ctx, &req->tx);
	rx = asr_fixed_ref(ctx, &req->rx);
	aggregate = asr_fixed_ref(ctx, &req->aggregate);
	if (!tx || !rx || !aggregate) {
		ret = -ESTALE;
		goto out;
	}
	if (tx == rx || tx == aggregate || rx == aggregate ||
	    tx->role != ASR_STAGING_ROLE_TX || rx->role != ASR_STAGING_ROLE_RX ||
	    aggregate->role != ASR_STAGING_ROLE_AGGREGATE ||
	    tx->logical_bytes != p->tx_bytes || rx->logical_bytes != p->rx_bytes ||
	    aggregate->logical_bytes != p->aggregate_bytes) {
		ret = -EINVAL;
		goto out;
	}
	if (tx->maps) {
		ret = -EBUSY;
		goto out;
	}
	if (tx->bytes > s->max_buffer_bytes || tx->bytes > s->pool_bytes - s->used_bytes ||
	    s->next_token == U64_MAX) {
		ret = -ENOSPC;
		goto out;
	}
	job = kzalloc(sizeof(*job), GFP_KERNEL);
	if (!job) {
		ret = -ENOMEM;
		goto out;
	}
	job->snapshot_bytes = tx->bytes;
	job->snapshot = dma_alloc_coherent(s->dma_dev, job->snapshot_bytes,
					   &job->snapshot_dma, GFP_KERNEL);
	if (!job->snapshot) {
		kfree(job);
		ret = -ENOMEM;
		goto out;
	}
	memcpy(job->snapshot, tx->cpu, tx->logical_bytes);
	memset((u8 *)job->snapshot + tx->logical_bytes, 0,
	       tx->bytes - tx->logical_bytes);
	job->owner = ctx;
	job->projection = p;
	job->tx = tx;
	job->rx = rx;
	job->aggregate = aggregate;
	job->token = ++s->next_token;
	tx->pins++;
	rx->pins++;
	aggregate->pins++;
	s->used_bytes += job->snapshot_bytes;
	s->job = job;
	if (!p->work_count) {
		ret = -EINVAL;
		goto rollback;
	}
	for (i = 0; i < p->work_count; i++) {
		const struct asr_fixed_work *w = &p->works[i];
		const u8 *param;

		if (w->tx_bytes < ASR_FIXED_PARAM_BYTES || w->tx_offset > p->tx_bytes ||
		    w->tx_bytes > p->tx_bytes - w->tx_offset) {
			ret = -EINVAL;
			goto rollback;
		}
		param = (const u8 *)job->snapshot + w->tx_offset;
		if (!i)
			za = param[0];
		if (param[0] != za) {
			ret = -EINVAL;
			goto rollback;
		}
		for (j = 1; j < ASR_FIXED_PARAM_BYTES; j++)
			if (param[j]) {
				ret = -EINVAL;
				goto rollback;
			}
	}
	req->token = job->token;
	mutex_unlock(&s->lock);
	ret = copy_to_user(up, req, sizeof(*req)) ? -EFAULT : 0;
	mutex_lock(&s->lock);
	if (!ret && s->removed)
		ret = -ENODEV;
	if (ret)
		goto rollback;
	job->published = true;
	goto out;
rollback:
	asr_fixed_drop_locked(s);
out:
	mutex_unlock(&s->lock);
	return ret;
}
