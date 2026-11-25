// SPDX-License-Identifier: GPL-2.0
/* Channel selection only: this staging driver does not submit descriptors. */
#include "asr_staging_internal.h"
#include <linux/device.h>
#include <linux/dma-mapping.h>
#include <linux/err.h>

int asr_provider_get(struct asr_staging *s)
{
	struct device *txdev, *rxdev;
	int ret;
	s->tx = dma_request_chan(s->dev, "mm2s");
	if (IS_ERR(s->tx)) {
		ret = PTR_ERR(s->tx);
		s->tx = NULL;
		return ret;
	}
	s->rx = dma_request_chan(s->dev, "s2mm");
	if (IS_ERR(s->rx)) {
		ret = PTR_ERR(s->rx);
		s->rx = NULL;
		goto fail;
	}
	txdev = dmaengine_get_dma_device(s->tx);
	rxdev = dmaengine_get_dma_device(s->rx);
	if (!txdev || txdev != rxdev) {
		ret = -EINVAL;
		goto fail;
	}
	if (!dma_can_mmap(txdev)) {
		ret = -EOPNOTSUPP;
		goto fail;
	}
	s->dma_dev = get_device(txdev);
	return 0;
fail:
	asr_provider_put(s);
	return ret;
}
void asr_provider_put(struct asr_staging *s)
{
	if (s->rx)
		dma_release_channel(s->rx);
	if (s->tx)
		dma_release_channel(s->tx);
	if (s->dma_dev)
		put_device(s->dma_dev);
	s->rx = NULL;
	s->tx = NULL;
	s->dma_dev = NULL;
}
