// SPDX-License-Identifier: GPL-2.0
/* P3-002 staging only; no accelerator programming or DMA transfers. */
#include "asr_staging_internal.h"
#include <linux/compat.h>
#include <linux/fs.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/slab.h>
#include <linux/uaccess.h>

static bool valid_header(const struct asr_staging_header *h, size_t size)
{
	return h->size == size && h->version == ASR_STAGING_ABI_VERSION && !h->flags;
}
long asr_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct asr_file *ctx = file->private_data;
	struct asr_staging *s = ctx->stage;
	void __user *up = (void __user *)arg;
	union {
		struct asr_staging_caps caps;
		struct asr_staging_alloc alloc;
		struct asr_staging_release release;
		struct asr_staging_submit submit;
		struct asr_staging_discard discard;
	} r;
	struct asr_buffer *b;
	size_t size;
	long ret = 0;
	if (cmd == ASR_STAGING_QUERY)
		size = sizeof(r.caps);
	else if (cmd == ASR_STAGING_ALLOC)
		size = sizeof(r.alloc);
	else if (cmd == ASR_STAGING_RELEASE)
		size = sizeof(r.release);
	else if (cmd == ASR_STAGING_SUBMIT_FIXED)
		size = sizeof(r.submit);
	else if (cmd == ASR_STAGING_DISCARD_FIXED)
		size = sizeof(r.discard);
	else
		return -ENOTTY;
	if (copy_from_user(&r, up, size))
		return -EFAULT;
	if (!valid_header(&r.caps.header, size))
		return -EINVAL;
	if (cmd == ASR_STAGING_QUERY &&
	    (r.caps.capabilities || r.caps.page_shift || r.caps.pool_bytes || r.caps.used_bytes ||
	     r.caps.max_buffer_bytes || r.caps.reserved))
		return -EINVAL;
	if (cmd == ASR_STAGING_ALLOC &&
	    (r.alloc.reserved || r.alloc.mapped_bytes || r.alloc.handle || r.alloc.generation ||
	     r.alloc.mmap_offset))
		return -EINVAL;
	if (cmd == ASR_STAGING_RELEASE && r.release.reserved)
		return -EINVAL;
	if (cmd == ASR_STAGING_SUBMIT_FIXED) {
		if (r.submit.reserved || r.submit.token)
			return -EINVAL;
		return asr_submit_fixed(ctx, &r.submit, up);
	}
	if (cmd == ASR_STAGING_DISCARD_FIXED && r.discard.reserved)
		return -EINVAL;
	mutex_lock(&s->lock);
	if (s->removed) {
		ret = -ENODEV;
		goto unlock;
	}
	if (cmd == ASR_STAGING_QUERY) {
		r.caps.capabilities = ASR_STAGING_CAP_COHERENT | ASR_STAGING_CAP_TX_MMAP |
			ASR_STAGING_CAP_FIXED_SUBMIT;
		r.caps.page_shift = PAGE_SHIFT;
		r.caps.pool_bytes = s->pool_bytes;
		r.caps.used_bytes = s->used_bytes;
		r.caps.max_buffer_bytes = s->max_buffer_bytes;
		mutex_unlock(&s->lock);
		return copy_to_user(up, &r.caps, size) ? -EFAULT : 0;
	}
	if (cmd == ASR_STAGING_ALLOC) {
		ret = asr_alloc_locked(ctx, &r.alloc, &b);
		if (ret)
			goto unlock;
		/* The xarray slot is reserved but invisible until the entire reply succeeds. */
		mutex_unlock(&s->lock);
		ret = copy_to_user(up, &r.alloc, size) ? -EFAULT : 0;
		mutex_lock(&s->lock);
		if (!ret && s->removed)
			ret = -ENODEV;
		if (!ret)
			ret = xa_err(xa_store(&ctx->buffers, b->id, b, GFP_NOWAIT));
		if (ret)
			asr_buffer_remove_locked(ctx, b);
		goto unlock;
	}
	if (cmd == ASR_STAGING_DISCARD_FIXED) {
		ret = asr_discard_fixed_locked(ctx, &r.discard);
		goto unlock;
	}
	if (!r.release.handle || r.release.handle > INT_MAX || r.release.generation != 1) {
		ret = -ESTALE;
		goto unlock;
	}
	b = xa_load(&ctx->buffers, (unsigned long)r.release.handle);
	if (!b) {
		ret = -ESTALE;
		goto unlock;
	}
	if (b->maps || b->pins) {
		ret = -EBUSY;
		goto unlock;
	}
	asr_buffer_remove_locked(ctx, b);
unlock:
	mutex_unlock(&s->lock);
	return ret;
}
static int asr_open(struct inode *inode, struct file *file)
{
	struct miscdevice *misc = file->private_data;
	struct asr_staging *s = container_of(misc, struct asr_staging, misc);
	struct asr_file *ctx;
	ctx = kzalloc(sizeof(*ctx), GFP_KERNEL);
	if (!ctx)
		return -ENOMEM;
	mutex_lock(&s->lock);
	if (s->removed) {
		mutex_unlock(&s->lock);
		kfree(ctx);
		return -ENODEV;
	}
	kref_get(&s->refs);
	mutex_unlock(&s->lock);
	ctx->stage = s;
	xa_init(&ctx->buffers);
	file->private_data = ctx;
	return nonseekable_open(inode, file);
}
static int asr_close(struct inode *inode, struct file *file)
{
	struct asr_file *ctx = file->private_data;
	asr_buffers_close(ctx);
	asr_stage_put(ctx->stage);
	kfree(ctx);
	return 0;
}
static const struct file_operations asr_fops = {
    .owner = THIS_MODULE,
    .open = asr_open,
    .release = asr_close,
    .unlocked_ioctl = asr_ioctl,
    .compat_ioctl = compat_ptr_ioctl,
    .mmap = asr_mmap,
};
static void asr_stage_free(struct kref *ref)
{
	struct asr_staging *s = container_of(ref, struct asr_staging, refs);
	asr_provider_put(s);
	put_device(s->dev);
	kfree(s);
}
void asr_stage_put(struct asr_staging *s)
{
	kref_put(&s->refs, asr_stage_free);
}
static int asr_probe(struct platform_device *pdev)
{
	struct asr_staging *s;
	u32 pool, max;
	int ret;
	ret = device_property_read_u32(&pdev->dev, "asr,pool-bytes", &pool);
	if (ret)
		return ret;
	ret = device_property_read_u32(&pdev->dev, "asr,max-buffer-bytes", &max);
	if (ret)
		return ret;
	if (max < PAGE_SIZE || max > pool)
		return -EINVAL;
	s = kzalloc(sizeof(*s), GFP_KERNEL);
	if (!s)
		return -ENOMEM;
	kref_init(&s->refs);
	mutex_init(&s->lock);
	s->dev = get_device(&pdev->dev);
	s->pool_bytes = pool;
	s->max_buffer_bytes = max;
	ret = asr_provider_get(s);
	if (ret)
		goto fail;
	s->misc.minor = MISC_DYNAMIC_MINOR;
	s->misc.name = "asr-staging";
	s->misc.fops = &asr_fops;
	s->misc.parent = &pdev->dev;
	s->misc.mode = 0600;
	ret = misc_register(&s->misc);
	if (ret)
		goto fail;
	platform_set_drvdata(pdev, s);
	return 0;
fail:
	asr_stage_put(s);
	return ret;
}
static void asr_remove(struct platform_device *pdev)
{
	struct asr_staging *s = platform_get_drvdata(pdev);
	mutex_lock(&s->lock);
	s->removed = true;
	mutex_unlock(&s->lock);
	misc_deregister(&s->misc);
	asr_stage_put(s);
}
static const struct of_device_id asr_of_match[] = {{.compatible = "asr,navigator-staging-v1"}, {}};
MODULE_DEVICE_TABLE(of, asr_of_match);
static struct platform_driver asr_driver = {
    .probe = asr_probe,
    .remove = asr_remove,
    .driver = {.name = "asr-staging", .of_match_table = asr_of_match, .suppress_bind_attrs = true},
};
module_platform_driver(asr_driver);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("ASR P3-002 coherent staging draft");

