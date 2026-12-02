// SPDX-License-Identifier: GPL-2.0
/* One-shot Navigator microphone bring-up fixture, separate from production UAPI. */
#include <linux/completion.h>
#include <linux/delay.h>
#include <linux/dmaengine.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/scatterlist.h>
#include <linux/uaccess.h>
#include <linux/workqueue.h>

#define AUDIO_DMA_BASE 0x40410000
#define GPIO_BASE 0x43c20000
#define WINDOW 0x10000
#define CTRL 0x00
#define STATUS 0x08
#define RESET BIT(0)
#define GO BIT(1)
#define ABORT BIT(2)
#define SHORT BIT(3)
#define LIVE BIT(4)
#define CODEC_READY BIT(0)
#define READY BIT(1)
#define BUSY BIT(2)
#define CLOSED BIT(3)
#define DONE BIT(4)
#define FAULT BIT(5)
#define TVALID BIT(6)
#define ACCEPTED BIT(8)
#define DMA_CR 0x30
#define DMA_SR 0x34
#define DMA_TAIL 0x40
#define DMA_RUN BIT(0)
#define DMA_RESET BIT(2)
#define DMA_HALTED BIT(0)
#define DMA_IDLE BIT(1)
#define DMA_SG BIT(3)
#define DMA_ERRORS 0x770
#define DMA_IRQ_STATUS GENMASK(14, 12)
#define DMA_IRQ_DELAY 1
#define FIXTURE_MASK GENMASK(31, 24)
#define FIXTURE_ID 0x4d000000
#define PERIOD_SAMPLES 4096
#define PERIOD_BYTES (PERIOD_SAMPLES * 4)
#define LIVE_PERIODS 224

static bool enable;
module_param(enable, bool, 0400);
static bool short_capture;
module_param(short_capture, bool, 0400);

struct mic_slot {
	void *pcm;
	dma_addr_t address;
	unsigned int sequence;
	struct completion ready;
	bool valid;
};

static struct {
	struct platform_device *consumer;
	struct dma_chan *channel;
	struct device *dma_dev;
	struct resource *gpio_region;
	void __iomem *gpio, *dma;
	struct completion stopped;
	struct mic_slot slots[LIVE_PERIODS];
	atomic_t opened;
	unsigned int periods;
	int irq, result;
} mic;

static void capture_callback(void *param, const struct dmaengine_result *result)
{
	struct mic_slot *slot = param;
	u32 sr = readl(mic.dma + DMA_SR);

	slot->valid = result && result->result == DMA_TRANS_NOERROR &&
		      !result->residue && !(sr & DMA_ERRORS);
	dma_rmb();
	pr_info("ASR_MIC PERIOD t_ns=%llu seq=%u bytes=%u valid=%u sr=0x%08x\n",
		ktime_get_ns(), slot->sequence, slot->valid ? PERIOD_BYTES : 0,
		slot->valid, sr);
	complete_all(&slot->ready);
}

static int arm_capture(void)
{
	struct dma_async_tx_descriptor *desc;
	struct scatterlist sg;
	dma_addr_t tail = 0;
	u32 i, cr, sr;

	for (i = 0; i < mic.periods; i++) {
		struct mic_slot *slot = &mic.slots[i];
		dma_cookie_t cookie;

		sg_init_table(&sg, 1);
		sg_dma_address(&sg) = slot->address;
		sg_dma_len(&sg) = PERIOD_BYTES;
		desc = dmaengine_prep_slave_sg(mic.channel, &sg, 1, DMA_DEV_TO_MEM,
					    DMA_PREP_INTERRUPT | DMA_CTRL_ACK);
		if (!desc)
			return -ENOMEM;
		tail = desc->phys;
		desc->callback_result = capture_callback;
		desc->callback_param = slot;
		cookie = dmaengine_submit(desc);
		if (dma_submit_error(cookie))
			return cookie;
		if (!tail || tail > 0x3fffffc0ULL || !IS_ALIGNED(tail, 64))
			return -ERANGE;
	}
	dma_wmb();
	dma_async_issue_pending(mic.channel);
	cr = readl(mic.dma + DMA_CR);
	sr = readl(mic.dma + DMA_SR);
	pr_info("ASR_MIC ARM t_ns=%llu periods=%u cr=0x%08x sr=0x%08x tail=0x%08x\n",
		ktime_get_ns(), mic.periods, cr, sr, readl(mic.dma + DMA_TAIL));
	if (!(cr & DMA_RUN) || (cr & DMA_RESET) || !(cr & BIT(13)) ||
	    ((cr >> 24) & 0xff) != DMA_IRQ_DELAY || !(sr & DMA_SG) ||
	    (sr & (DMA_HALTED | DMA_ERRORS)) || readl(mic.dma + DMA_TAIL) != tail)
		return -EIO;
	return 0;
}

static void trace_stop_stage(const char *stage, const char *edge, int rc)
{
	pr_info("ASR_MIC STOP_STAGE t_ns=%llu stage=%s edge=%s rc=%d\n",
		ktime_get_ns(), stage, edge, rc);
}

static bool stop_dma(void)
{
	u32 cr, sr;
	int rc, poll;

	pr_info("ASR_MIC DMA_TERMINATE_BEGIN t_ns=%llu\n", ktime_get_ns());
	/* Spell out terminate_sync so a blocked provider call is distinguishable
	 * from a blocked callback drain. Neither return alone proves stop.
	 */
	trace_stop_stage("provider_terminate", "begin", 0);
	rc = dmaengine_terminate_async(mic.channel);
	trace_stop_stage("provider_terminate", "end", rc);
	if (!rc) {
		trace_stop_stage("provider_drain", "begin", 0);
		dmaengine_synchronize(mic.channel);
		trace_stop_stage("provider_drain", "end", 0);
	}
	pr_info("ASR_MIC DMA_TERMINATE_END t_ns=%llu rc=%d\n", ktime_get_ns(), rc);
	trace_stop_stage("halt_readback", "begin", 0);
	poll = readl_poll_timeout(mic.dma + DMA_CR, cr,
		!(cr & (DMA_RUN | DMA_RESET)) && (readl(mic.dma + DMA_SR) & DMA_HALTED),
		100, 1000000);
	trace_stop_stage("halt_readback", "end", poll);
	trace_stop_stage("irq_sync", "begin", 0);
	synchronize_irq(mic.irq);
	trace_stop_stage("irq_sync", "end", 0);
	trace_stop_stage("callback_drain", "begin", 0);
	dmaengine_synchronize(mic.channel);
	trace_stop_stage("callback_drain", "end", 0);
	cr = readl(mic.dma + DMA_CR);
	sr = readl(mic.dma + DMA_SR);
	pr_info("ASR_MIC DMA_STOP t_ns=%llu rc=%d poll=%d cr=0x%08x sr=0x%08x\n",
		ktime_get_ns(), rc, poll, cr, sr);
	return !rc && !poll && !(cr & (DMA_RUN | DMA_RESET)) &&
		(sr & (DMA_SG | DMA_HALTED)) == (DMA_SG | DMA_HALTED) &&
		!(sr & (DMA_ERRORS | DMA_IRQ_STATUS));
}

static bool reset_capture_source(u32 mode)
{
	u32 status;
	int rc;

	trace_stop_stage("source_reset", "begin", 0);
	writel(RESET, mic.gpio + CTRL);
	readl(mic.gpio + STATUS);
	udelay(10);
	writel(mode, mic.gpio + CTRL);
	rc = readl_poll_timeout(mic.gpio + STATUS, status,
		(status & (FIXTURE_MASK | CODEC_READY | READY | BUSY | CLOSED |
			   DONE | FAULT | TVALID | ACCEPTED)) ==
		(FIXTURE_ID | CODEC_READY | READY), 1000, 2000000);
	pr_info("ASR_MIC SOURCE_RESET t_ns=%llu rc=%d status=0x%08x\n",
		ktime_get_ns(), rc, status);
	trace_stop_stage("source_reset", "end", rc);
	return !rc;
}

static void capture_worker(struct work_struct *work)
{
	const u32 mode = short_capture ? SHORT : LIVE;
	u64 deadline, last_open = 0;
	u32 status, i;
	int rc;
	bool closed = false, safe = true;

	pr_info("ASR_MIC CONFIG t_ns=%llu mode=CPU_ONLY source=mic route=es8388-s2mm-sg epoch=1 periods=%u period_samples=%u\n",
		ktime_get_ns(), mic.periods, PERIOD_SAMPLES);
	status = readl(mic.gpio + STATUS);
	if ((status & FIXTURE_MASK) != FIXTURE_ID) {
		rc = -ENODEV;
		goto finish;
	}
	writel(RESET, mic.gpio + CTRL);
	udelay(10);
	writel(mode, mic.gpio + CTRL);
	rc = readl_poll_timeout(mic.gpio + STATUS, status,
		(status & (CODEC_READY | READY | FAULT)) == (CODEC_READY | READY),
		1000, 2000000);
	if (rc)
		goto finish;
	rc = arm_capture();
	if (rc)
		goto halt;
	pr_info("ASR_MIC START t_ns=%llu epoch=1 periods=%u\n", ktime_get_ns(), mic.periods);
	writel(mode | GO, mic.gpio + CTRL);
	deadline = ktime_get_ns() + 25ULL * NSEC_PER_SEC;
	for (;;) {
		u64 before_read = ktime_get_ns();

		status = readl(mic.gpio + STATUS);
		if (status & FAULT || readl(mic.dma + DMA_SR) & DMA_ERRORS) {
			rc = -EIO;
			break;
		}
		if (!closed && (status & CLOSED)) {
			closed = true;
			pr_info("ASR_MIC SOURCE_CLOSED t_ns=%llu last_open_ns=%llu status=0x%08x\n",
				ktime_get_ns(), last_open, status);
		}
		if (!closed && (status & (BUSY | ACCEPTED)) == (BUSY | ACCEPTED))
			last_open = before_read;
		if (closed && (status & DONE) && !(status & TVALID) &&
		    completion_done(&mic.slots[mic.periods - 1].ready)) {
			rc = last_open ? 0 : -EIO;
			for (i = 0; i < mic.periods; i++)
				if (!try_wait_for_completion(&mic.slots[i].ready) || !mic.slots[i].valid)
					rc = -EIO;
			break;
		}
		if (before_read >= deadline) {
			rc = -ETIMEDOUT;
			break;
		}
		usleep_range(1000, 1800);
	}
halt:
	if (rc) {
		trace_stop_stage("source_abort", "begin", 0);
		writel(mode | ABORT, mic.gpio + CTRL);
		readl(mic.gpio + STATUS);
		trace_stop_stage("source_abort", "end", 0);
	}
	safe = stop_dma();
	if (safe && rc)
		safe = reset_capture_source(mode);
	if (!safe) {
		/* Keep the worker's module reference when the stop is unproved. */
		rc = -EIO;
	}
	pr_info("ASR_MIC STOP t_ns=%llu safe=%u result=%d status=0x%08x\n",
		ktime_get_ns(), safe, rc, readl(mic.gpio + STATUS));
finish:
	if (rc)
		pr_err("ASR_MIC FAIL t_ns=%llu result=%d status=0x%08x\n", ktime_get_ns(), rc, status);
	mic.result = rc;
	for (i = 0; i < mic.periods; i++)
		complete_all(&mic.slots[i].ready);
	complete_all(&mic.stopped);
	if (safe)
		module_put(THIS_MODULE);
}

static DECLARE_WORK(mic_work, capture_worker);

static int mic_open(struct inode *inode, struct file *file)
{
	if (atomic_xchg(&mic.opened, 1))
		return -EBUSY;
	/* The finite DMA session may outlive the last file reference. */
	__module_get(THIS_MODULE);
	queue_work(system_long_wq, &mic_work);
	return nonseekable_open(inode, file);
}

static ssize_t mic_read(struct file *file, char __user *dest, size_t len, loff_t *pos)
{
	struct mic_slot *slot;
	unsigned int seq = *pos / PERIOD_BYTES;
	unsigned int offset = *pos % PERIOD_BYTES;
	int rc;

	if (!len)
		return 0;
	if (seq >= mic.periods) {
		rc = wait_for_completion_interruptible(&mic.stopped);
		return rc ? rc : mic.result;
	}
	slot = &mic.slots[seq];
	rc = wait_for_completion_interruptible(&slot->ready);
	if (rc)
		return rc;
	if (!slot->valid)
		return -EIO;
	len = min_t(size_t, len, PERIOD_BYTES - offset);
	if (copy_to_user(dest, (u8 *)slot->pcm + offset, len))
		return -EFAULT;
	*pos += len;
	return len;
}

static int mic_release(struct inode *inode, struct file *file)
{
	/*
	 * Let the one-shot source reach its final TLAST. On this fixture, an
	 * in-flight abort can block inside the Xilinx DMAEngine provider.
	 */
	if (!completion_done(&mic.stopped))
		pr_info("ASR_MIC READER_CLOSED t_ns=%llu\n", ktime_get_ns());
	return 0;
}

static const struct file_operations mic_fops = {
	.owner = THIS_MODULE,
	.open = mic_open,
	.read = mic_read,
	.release = mic_release,
};

static struct miscdevice mic_device = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "asr-mic-live",
	.fops = &mic_fops,
	.mode = 0400,
};

static void free_resources(void)
{
	u32 i;

	for (i = 0; i < mic.periods; i++)
		if (mic.slots[i].pcm)
			dma_free_coherent(mic.dma_dev, PERIOD_BYTES, mic.slots[i].pcm,
					  mic.slots[i].address);
	if (mic.channel)
		dma_release_channel(mic.channel);
	if (mic.dma)
		iounmap(mic.dma);
	if (mic.gpio)
		iounmap(mic.gpio);
	if (mic.gpio_region)
		release_mem_region(GPIO_BASE, WINDOW);
	if (mic.consumer)
		put_device(&mic.consumer->dev);
}

static int __init mic_init(void)
{
	struct device_node *node, *channel_node = NULL;
	struct of_phandle_args provider;
	struct resource reg;
	u32 i;
	int rc = -ENODEV;

	if (!enable)
		return -EPERM;
	node = of_find_compatible_node(NULL, NULL, "asr,navigator-mic-live-v1");
	if (!node)
		return -ENODEV;
	if (of_address_to_resource(node, 0, &reg) || reg.start != GPIO_BASE ||
	    resource_size(&reg) != WINDOW || of_parse_phandle_with_args(node, "dmas", "#dma-cells", 0, &provider))
		goto put_node;
	if (provider.args_count != 1 || provider.args[0] != 1 ||
	    !of_device_is_compatible(provider.np, "xlnx,axi-dma-1.00.a") ||
	    of_address_to_resource(provider.np, 0, &reg) || reg.start != AUDIO_DMA_BASE ||
	    resource_size(&reg) != WINDOW || !of_property_read_bool(provider.np, "xlnx,include-sg"))
		goto put_provider;
	channel_node = of_get_next_available_child(provider.np, NULL);
	if (!channel_node || !of_device_is_compatible(channel_node, "xlnx,axi-dma-s2mm-channel"))
		goto put_provider;
	mic.irq = of_irq_get(channel_node, 0);
	if (mic.irq <= 0)
		goto put_provider;
	mic.consumer = of_find_device_by_node(node);
	if (!mic.consumer)
		goto put_provider;
	mic.gpio_region = request_mem_region(GPIO_BASE, WINDOW, "asr_mic_live");
	if (!mic.gpio_region) {
		rc = -EBUSY;
		goto put_provider;
	}
	mic.gpio = ioremap(GPIO_BASE, WINDOW);
	mic.dma = ioremap(AUDIO_DMA_BASE, WINDOW);
	if (!mic.gpio || !mic.dma || (readl(mic.gpio + STATUS) & FIXTURE_MASK) != FIXTURE_ID)
		goto put_provider;
	mic.channel = dma_request_chan(&mic.consumer->dev, "s2mm");
	if (IS_ERR(mic.channel)) {
		rc = PTR_ERR(mic.channel);
		mic.channel = NULL;
		goto put_provider;
	}
	mic.dma_dev = dmaengine_get_dma_device(mic.channel);
	mic.periods = short_capture ? 2 : LIVE_PERIODS;
	init_completion(&mic.stopped);
	for (i = 0; i < mic.periods; i++) {
		struct mic_slot *slot = &mic.slots[i];

		init_completion(&slot->ready);
		slot->sequence = i;
		slot->pcm = dma_alloc_coherent(mic.dma_dev, PERIOD_BYTES, &slot->address, GFP_KERNEL);
		if (!slot->pcm) {
			rc = -ENOMEM;
			goto put_provider;
		}
		if (slot->address > 0x40000000ULL - PERIOD_BYTES || !IS_ALIGNED(slot->address, 4)) {
			rc = -ERANGE;
			goto put_provider;
		}
	}
	rc = misc_register(&mic_device);
put_provider:
	of_node_put(channel_node);
	of_node_put(provider.np);
put_node:
	of_node_put(node);
	if (rc)
		free_resources();
	return rc;
}

static void __exit mic_exit(void)
{
	misc_deregister(&mic_device);
	/* The last module_put can race with the worker's return. */
	flush_work(&mic_work);
	free_resources();
}

module_init(mic_init);
module_exit(mic_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Navigator ES8388 finite live SG DMA bring-up fixture");
