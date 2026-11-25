// SPDX-License-Identifier: GPL-2.0
#include "asr_staging_internal.h"
#include <linux/atomic.h>
#include <linux/dma-mapping.h>
#include <linux/limits.h>
#include <linux/mm.h>
#include <linux/overflow.h>
#include <linux/slab.h>

/* IDs are never recycled during this module lifetime, including across devices. */
static atomic64_t asr_next_id = ATOMIC64_INIT(0);
static u64 asr_claim_id(void)
{
	s64 old, seen;
	do {
		old = atomic64_read(&asr_next_id);
		if (old >= INT_MAX)
			return 0;
		seen = atomic64_cmpxchg(&asr_next_id, old, old + 1);
	} while (seen != old);
	return old + 1;
}

int asr_alloc_locked(struct asr_file *ctx, struct asr_staging_alloc *r, struct asr_buffer **out)
{
	struct asr_staging *s = ctx->stage;
	struct asr_buffer *b;
	u64 rounded, id;
	int ret;
	if (r->role < ASR_STAGING_ROLE_TX || r->role > ASR_STAGING_ROLE_AGGREGATE ||
	    !r->length_bytes || r->length_bytes > SIZE_MAX ||
	    check_add_overflow((u64)r->length_bytes, (u64)PAGE_SIZE - 1, &rounded))
		return -EINVAL;
	rounded &= ~((u64)PAGE_SIZE - 1);
	if (!rounded || rounded > SIZE_MAX)
		return -EINVAL;
	if (rounded > s->max_buffer_bytes || rounded > s->pool_bytes - s->used_bytes)
		return -ENOSPC;
	id = asr_claim_id();
	if (!id)
		return -ENOSPC;
	b = kzalloc(sizeof(*b), GFP_KERNEL);
	if (!b)
		return -ENOMEM;
	b->stage = s;
	b->bytes = rounded;
	b->logical_bytes = r->length_bytes;
	b->id = id;
	b->role = r->role;
	b->cpu = dma_alloc_coherent(s->dma_dev, b->bytes, &b->dma, GFP_KERNEL);
	if (!b->cpu) {
		kfree(b);
		return -ENOMEM;
	}
	memset(b->cpu, 0, b->bytes);
	ret = xa_reserve(&ctx->buffers, b->id, GFP_KERNEL);
	if (ret) {
		dma_free_coherent(s->dma_dev, b->bytes, b->cpu, b->dma);
		kfree(b);
		return ret;
	}
	s->used_bytes += rounded;
	r->mapped_bytes = rounded;
	r->handle = id;
	r->generation = 1;
	r->mmap_offset = r->role == ASR_STAGING_ROLE_TX ? id << PAGE_SHIFT : 0;
	*out = b;
	return 0;
}
void asr_buffer_remove_locked(struct asr_file *ctx, struct asr_buffer *b)
{
	xa_erase(&ctx->buffers, b->id);
	b->stage->used_bytes -= b->bytes;
	dma_free_coherent(b->stage->dma_dev, b->bytes, b->cpu, b->dma);
	kfree(b);
}
void asr_buffers_close(struct asr_file *ctx)
{
	struct asr_buffer *b;
	unsigned long id;
	mutex_lock(&ctx->stage->lock);
	asr_fixed_close_locked(ctx);
	xa_for_each(&ctx->buffers, id, b) asr_buffer_remove_locked(ctx, b);
	mutex_unlock(&ctx->stage->lock);
	xa_destroy(&ctx->buffers);
}
static void asr_vma_open(struct vm_area_struct *vma)
{
	struct asr_buffer *b = vma->vm_private_data;
	mutex_lock(&b->stage->lock);
	b->maps++;
	mutex_unlock(&b->stage->lock);
}
static void asr_vma_close(struct vm_area_struct *vma)
{
	struct asr_buffer *b = vma->vm_private_data;
	mutex_lock(&b->stage->lock);
	b->maps--;
	mutex_unlock(&b->stage->lock);
}
static const struct vm_operations_struct asr_vm_ops = {
    .open = asr_vma_open,
    .close = asr_vma_close,
};
int asr_mmap(struct file *file, struct vm_area_struct *vma)
{
	struct asr_file *ctx = file->private_data;
	struct asr_staging *s = ctx->stage;
	struct asr_buffer *b;
	const struct vm_operations_struct *initial_ops = vma->vm_ops;
	void *initial_private = vma->vm_private_data;
	int ret;
	mutex_lock(&s->lock);
	if (s->removed) {
		ret = -ENODEV;
		goto out;
	}
	if (!vma->vm_pgoff) {
		ret = -EINVAL;
		goto out;
	}
	b = xa_load(&ctx->buffers, vma->vm_pgoff);
	if (!b) {
		ret = -ESTALE;
		goto out;
	}
	if (b->pins) {
		ret = -EBUSY;
		goto out;
	}
	if (b->role != ASR_STAGING_ROLE_TX || (vma->vm_flags & VM_EXEC)) {
		ret = -EACCES;
		goto out;
	}
	if (!(vma->vm_flags & VM_SHARED) || vma->vm_end - vma->vm_start != b->bytes) {
		ret = -EINVAL;
		goto out;
	}
	vm_flags_clear(vma, VM_MAYEXEC);
	vm_flags_set(vma, VM_DONTEXPAND | VM_DONTDUMP | VM_DONTCOPY);
	vma->vm_pgoff = 0;
	ret = dma_mmap_coherent(s->dma_dev, vma, b->cpu, b->dma, b->bytes);
	if (ret)
		goto out;
	/* The MM core may initialize vm_ops to a dummy table. Reject only
	 * changes made by the DMA mapper; those need lifecycle integration.
	 */
	if (vma->vm_ops != initial_ops || vma->vm_private_data != initial_private) {
		/* Keep the allocation pinned through mmap failure cleanup. The backend's
		 * callbacks and private data remain untouched; final file close reclaims it.
		 */
		b->maps++;
		ret = -EOPNOTSUPP;
		goto out;
	}
	vma->vm_private_data = b;
	vma->vm_ops = &asr_vm_ops;
	b->maps++; /* mmap core does not call ->open for the initial VMA. */
out:
	mutex_unlock(&s->lock);
	return ret;
}
