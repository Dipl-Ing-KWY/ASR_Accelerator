// SPDX-License-Identifier: GPL-2.0
/* Offline integration candidate. No probe, module_init, IRQ or doorbell. */
#include <linux/dma-mapping.h>
#include <linux/module.h>
#include <linux/interrupt.h>
#include <linux/string.h>
#include "lease.h"

struct fixed_backing {
	struct smoke_lease lease;
	struct device *dev;
	dma_addr_t dma;
};

int w0_smoke_prepare(struct fixed_backing *b, struct device *dma_dev,
		     const void *a, const void *panel);
int w0_smoke_prepare(struct fixed_backing *b, struct device *dma_dev,
		     const void *a, const void *panel)
{
	unsigned char *arena;
	int err = -ENOMEM;

	/* dma_dev must represent the HP0 master with validated 32-bit DMA ops. */
	if (b->dev || !dma_dev || !a || !panel)
		return -EINVAL;
	if (!try_module_get(THIS_MODULE))
		return -ENODEV;
	b->dev = get_device(dma_dev);
	if (!b->dev)
		goto put_module;
	arena = dma_alloc_coherent(b->dev, ARENA_BYTES, &b->dma, GFP_KERNEL);
	if (!arena)
		goto put_device;
	if (!smoke_reserve(&b->lease, arena, b->dma, a, panel)) {
		err = -ERANGE;
		dma_free_coherent(b->dev, ARENA_BYTES, arena, b->dma);
		goto put_device;
	}
	dma_wmb();
	return 0;

put_device:
	put_device(b->dev);
	b->dev = NULL;
put_module:
	module_put(THIS_MODULE);
	return err;
}

/* Worker context, caller holds a separate lifetime ref and the submit mutex.
 * The IRQ handler must not take that mutex. Snapshot before ACK; the caller
 * must already have masked new IRQ entries and verified device deassertion.
 * No callers until those conditions and platform teardown are verified. */
struct smoke_completion {
	struct fixed_backing *b;
	const void *gold;
	int irq;
	bool ack_deasserted;
};

static int wait_handler(void *arg)
{
	struct smoke_completion *c = arg;

	if (!c->ack_deasserted || c->irq <= 0)
		return 0;
	synchronize_irq(c->irq);
	return 1;
}

static int compare_private_c(void *arg)
{
	struct smoke_completion *c = arg;

	dma_rmb(); /* dma_alloc_coherent storage; order device writes before reads */
	return !memcmp(c->b->lease.arena + A_BYTES + B_BYTES, c->gold, C_BYTES);
}

static void release_verified(void *arg)
{
	struct fixed_backing *b = ((struct smoke_completion *)arg)->b;

	dma_free_coherent(b->dev, ARENA_BYTES, b->lease.arena, b->dma);
	b->lease.arena = NULL;
	put_device(b->dev);
	b->dev = NULL;
	module_put(THIS_MODULE);
}

int w0_smoke_finish(struct smoke_completion *c, const struct asr_w0_terminal *irq);
int w0_smoke_finish(struct smoke_completion *c, const struct asr_w0_terminal *irq)
{
	static const struct asr_w0_retire_ops ops = {
		wait_handler, compare_private_c, release_verified
	};

	/* Publish only the comparison verdict. Timeout passes a NULL snapshot. */
	return asr_w0_finish(&c->b->lease.owner, &c->b->lease.job, irq, &ops, c);
}

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Offline fixed FFN3 coherent lease review object");
