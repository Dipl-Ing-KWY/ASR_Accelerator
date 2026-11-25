/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_STAGING_INTERNAL_H
#define ASR_STAGING_INTERNAL_H

#include "asr_uapi.h"
#include <linux/dmaengine.h>
#include <linux/kref.h>
#include <linux/miscdevice.h>
#include <linux/mutex.h>
#include <linux/xarray.h>

struct asr_fixed_job;
struct asr_staging {
	struct kref refs;
	struct mutex lock; /* device state, accounting, all registries and map refs */
	struct device *dev, *dma_dev;
	struct dma_chan *tx, *rx;
	struct miscdevice misc;
	u64 pool_bytes, used_bytes, max_buffer_bytes;
	bool removed;
	struct asr_fixed_job *job;
	u64 next_token;
};
struct asr_file {
	struct asr_staging *stage;
	struct xarray buffers;
};
struct asr_buffer {
	struct asr_staging *stage;
	void *cpu;
	dma_addr_t dma;
	size_t bytes;
	u64 logical_bytes;
	unsigned int pins;
	unsigned long id;
	u64 maps;
	u32 role;
};
long asr_submit_fixed(struct asr_file *ctx, struct asr_staging_submit *req, void __user *up);
long asr_discard_fixed_locked(struct asr_file *ctx, const struct asr_staging_discard *req);
void asr_fixed_close_locked(struct asr_file *ctx);
int asr_provider_get(struct asr_staging *s);
void asr_provider_put(struct asr_staging *s);
void asr_stage_put(struct asr_staging *s);
long asr_ioctl(struct file *file, unsigned int cmd, unsigned long arg);
int asr_mmap(struct file *file, struct vm_area_struct *vma);
void asr_buffers_close(struct asr_file *ctx);
int asr_alloc_locked(struct asr_file *ctx, struct asr_staging_alloc *req, struct asr_buffer **out);
void asr_buffer_remove_locked(struct asr_file *ctx, struct asr_buffer *b);
#endif
