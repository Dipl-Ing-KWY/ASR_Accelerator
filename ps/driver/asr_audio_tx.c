// SPDX-License-Identifier: GPL-2.0
/* Single-request fixed WAV TX qualification device for Navigator V3.9. */
#include <linux/atomic.h>
#include <linux/compat.h>
#include <linux/completion.h>
#include <linux/delay.h>
#include <linux/dmaengine.h>
#include <linux/dma-mapping.h>
#include <linux/err.h>
#include <linux/fs.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/ktime.h>
#include <linux/math64.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
#include <linux/platform_device.h>
#include <linux/refcount.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <linux/spinlock.h>
#include <linux/uaccess.h>
#include <linux/version.h>

#include "asr_audio_tx_uapi.h"

#define TX_COMPATIBLE "asr,navigator-audio-tx-wav-v1"
#define TX_DMA_COMPATIBLE "xlnx,axi-dma-1.00.a"
#define TX_DMA_CHANNEL_COMPATIBLE "xlnx,axi-dma-mm2s-channel"
#define TX_GPIO_BASE 0x43c30000ULL
#define TX_DMA_BASE 0x40420000ULL
#define TX_WINDOW_BYTES 0x10000U
#define TX_DMA_SPI 33U
#define TX_MAX_FRAMES 480000U
#define TX_FRAME_BYTES 4U
#define TX_BUFFER_BYTES (TX_MAX_FRAMES * TX_FRAME_BYTES)
#define TX_ARM BIT(31)
#define TX_STOP BIT(30)
#define TX_DRAIN_INPUT BIT(29)
#define TX_FRAME_COUNT GENMASK(23, 0)
#define TX_STATUS_OFFSET 0x08
#define TX_STATUS_TAG GENMASK(31, 28)
#define TX_STATUS_TAG_VALUE 0xe0000000U
#define TX_STATUS_READY BIT(27)
#define TX_STATUS_DRAINED_MUTED BIT(26)
#define TX_STATUS_STOPPED_MUTED BIT(25)
#define TX_STATUS_FAULT BIT(24)
#define TX_DMA_CR_OFFSET 0x00
#define TX_DMA_SR_OFFSET 0x04
#define TX_DMA_CR_RUNSTOP BIT(0)
#define TX_DMA_CR_RESET BIT(2)
#define TX_DMA_SR_HALTED BIT(0)
#define TX_DMA_SR_IDLE BIT(1)
#define TX_DMA_SR_SGINCL BIT(3)
#define TX_DMA_SR_ERROR (GENMASK(10, 4) | BIT(14) | BIT(15))
#define TX_PREPARE_TIMEOUT_NS (2ULL * NSEC_PER_SEC)
#define TX_STOP_TIMEOUT_NS (2ULL * NSEC_PER_SEC)
#define TX_FIXED_GUARD_NS (50ULL * NSEC_PER_MSEC)
#define TX_RUN_MARGIN_NS (2ULL * NSEC_PER_SEC)
#define TX_POLL_US 1000
#define TX_STABLE_DELAY_US 20

struct asr_audio_tx;

struct asr_audio_tx_callback {
	struct completion complete;
	spinlock_t lock;
	bool seen;
	enum dmaengine_tx_result result;
	u32 residue;
	u64 timestamp_ns;
};

struct asr_audio_tx {
	struct platform_device *pdev;
	struct device *dma_dev;
	struct dma_chan *channel;
	struct resource *gpio_region;
	void __iomem *gpio;
	void __iomem *dma_regs;
	void *buffer;
	dma_addr_t dma_address;
	size_t buffer_bytes;
	struct miscdevice misc;
	struct mutex write_lock;
	spinlock_t status_lock;
	struct asr_audio_tx_status_v1 status;
	struct asr_audio_tx_callback callback;
	struct kref ref;
	atomic_t opened;
	dma_cookie_t cookie;
	bool issued;
	bool misc_registered;
	bool removing;
	bool quarantined;
	bool quarantine_pin;
};

static void asr_tx_kref_release(struct kref *ref);

static void asr_tx_status_set(struct asr_audio_tx *tx, u32 state, u32 result,
			      u32 dma_result, u32 reason, u32 frames,
			      u32 hardware)
{
	unsigned long flags;
	spin_lock_irqsave(&tx->status_lock, flags);
	tx->status.state = state;
	tx->status.result = result;
	tx->status.dma_result = dma_result;
	tx->status.reason = reason;
	tx->status.sent_frames = frames;
	tx->status.hardware_status = hardware;
	spin_unlock_irqrestore(&tx->status_lock, flags);
}

static void asr_tx_status_hw(struct asr_audio_tx *tx, u32 hardware)
{
	unsigned long flags;
	spin_lock_irqsave(&tx->status_lock, flags);
	tx->status.hardware_status = hardware;
	if ((hardware & TX_STATUS_TAG) == TX_STATUS_TAG_VALUE)
		tx->status.sent_frames = hardware & TX_FRAME_COUNT;
	spin_unlock_irqrestore(&tx->status_lock, flags);
}

static u32 asr_tx_hw_read(struct asr_audio_tx *tx)
{
	return readl(tx->gpio + TX_STATUS_OFFSET);
}

static bool asr_tx_hw_stable(struct asr_audio_tx *tx, u32 *snapshot)
{
	u32 first, second;

	first = asr_tx_hw_read(tx);
	udelay(TX_STABLE_DELAY_US);
	second = asr_tx_hw_read(tx);
	asr_tx_status_hw(tx, second);
	if (first != second || (second & TX_STATUS_TAG) != TX_STATUS_TAG_VALUE)
		return false;
	*snapshot = second;
	return true;
}

/* Combined with the completed cookie and the sink's matching TLAST. */
static bool asr_tx_dma_idle_stable(struct asr_audio_tx *tx)
{
	u32 cr1, sr1, cr2, sr2;

	cr1 = readl(tx->dma_regs + TX_DMA_CR_OFFSET);
	sr1 = readl(tx->dma_regs + TX_DMA_SR_OFFSET);
	udelay(TX_STABLE_DELAY_US);
	cr2 = readl(tx->dma_regs + TX_DMA_CR_OFFSET);
	sr2 = readl(tx->dma_regs + TX_DMA_SR_OFFSET);
	return cr1 == cr2 && sr1 == sr2 &&
		(cr2 & (TX_DMA_CR_RUNSTOP | TX_DMA_CR_RESET)) == TX_DMA_CR_RUNSTOP &&
		(sr2 & (TX_DMA_SR_HALTED | TX_DMA_SR_IDLE | TX_DMA_SR_SGINCL | TX_DMA_SR_ERROR)) ==
		(TX_DMA_SR_IDLE | TX_DMA_SR_SGINCL);
}

static bool asr_tx_wait_ready(struct asr_audio_tx *tx, u64 deadline_ns,
			      u32 *snapshot)
{
	while (ktime_get_ns() < deadline_ns) {
		u32 status;
		if (asr_tx_hw_stable(tx, &status) && !(status & TX_STATUS_FAULT) &&
		    (status & TX_STATUS_READY) && !(status & TX_FRAME_COUNT)) {
			*snapshot = status;
			return true;
		}
		usleep_range(TX_POLL_US, TX_POLL_US + 500);
	}
	return false;
}

static bool asr_tx_wait_terminal(struct asr_audio_tx *tx, u32 requested,
				u64 deadline_ns, u32 *snapshot)
{
	while (ktime_get_ns() < deadline_ns) {
		u32 status;
		if (asr_tx_hw_stable(tx, &status)) {
			if (status & TX_STATUS_FAULT)
				return false;
			if ((status & TX_FRAME_COUNT) > requested)
				return false;
			if ((status & TX_STATUS_DRAINED_MUTED) &&
			    (status & TX_FRAME_COUNT) == requested) {
				*snapshot = status;
				return true;
			}
		}
		usleep_range(TX_POLL_US, TX_POLL_US + 500);
	}
	return false;
}

static bool asr_tx_wait_stopped(struct asr_audio_tx *tx, u32 requested,
			       u64 deadline_ns, u32 *snapshot)
{
	while (ktime_get_ns() < deadline_ns) {
		u32 status;
		if (asr_tx_hw_stable(tx, &status) &&
		    (status & TX_STATUS_STOPPED_MUTED) &&
		    (status & TX_FRAME_COUNT) <= requested) {
			*snapshot = status;
			return true;
		}
		usleep_range(TX_POLL_US, TX_POLL_US + 500);
	}
	return false;
}

static bool asr_tx_clear_and_prove(struct asr_audio_tx *tx, u64 deadline_ns,
				   u32 *snapshot)
{
	writel(0, tx->gpio);
	readl(tx->gpio);
	while (ktime_get_ns() < deadline_ns) {
		u32 status;
		if (asr_tx_hw_stable(tx, &status) &&
		    (status & TX_STATUS_READY) &&
		    !(status & (TX_STATUS_DRAINED_MUTED | TX_STATUS_STOPPED_MUTED)) &&
		    !(status & TX_STATUS_FAULT) && !(status & TX_FRAME_COUNT)) {
			*snapshot = status;
			return true;
		}
		usleep_range(TX_POLL_US, TX_POLL_US + 500);
	}
	return false;
}

static bool asr_tx_wait_guard(struct asr_audio_tx *tx, u32 expected_frames,
			      bool drained, u32 *snapshot)
{
	u32 status;
	u64 end_ns;

	if (!asr_tx_hw_stable(tx, &status) || (status & TX_STATUS_FAULT) ||
	    (status & TX_FRAME_COUNT) != expected_frames ||
	    !(status & (drained ? TX_STATUS_DRAINED_MUTED : TX_STATUS_STOPPED_MUTED)))
		return false;
	end_ns = ktime_get_ns() + TX_FIXED_GUARD_NS;
	while (ktime_get_ns() < end_ns) {
		usleep_range(500, 1000);
		if (!asr_tx_hw_stable(tx, &status) || (status & TX_STATUS_FAULT) ||
		    (status & TX_FRAME_COUNT) != expected_frames ||
		    !(status & (drained ? TX_STATUS_DRAINED_MUTED : TX_STATUS_STOPPED_MUTED)))
			return false;
	}
	*snapshot = status;
	return true;
}

static void asr_tx_dma_done(void *arg, const struct dmaengine_result *result)
{
	struct asr_audio_tx *tx = arg;
	unsigned long flags;

	spin_lock_irqsave(&tx->callback.lock, flags);
	tx->callback.seen = true;
	tx->callback.result = result ? result->result : DMA_TRANS_ABORTED;
	tx->callback.residue = result ? result->residue : U32_MAX;
	tx->callback.timestamp_ns = ktime_get_ns();
	spin_unlock_irqrestore(&tx->callback.lock, flags);
	complete_all(&tx->callback.complete);
}

static u32 asr_tx_dma_result(struct asr_audio_tx *tx)
{
	unsigned long flags;
	enum dmaengine_tx_result result;

	spin_lock_irqsave(&tx->callback.lock, flags);
	result = tx->callback.result;
	spin_unlock_irqrestore(&tx->callback.lock, flags);
	switch (result) {
	case DMA_TRANS_NOERROR:
		return ASR_AUDIO_TX_DMA_SUCCESS;
	case DMA_TRANS_ABORTED:
		return ASR_AUDIO_TX_DMA_ABORTED;
	case DMA_TRANS_READ_FAILED:
	case DMA_TRANS_WRITE_FAILED:
		return ASR_AUDIO_TX_DMA_ERROR;
	default:
		return ASR_AUDIO_TX_DMA_UNKNOWN;
	}
}

static bool asr_tx_callback_ok(struct asr_audio_tx *tx)
{
	unsigned long flags;
	bool ok;

	spin_lock_irqsave(&tx->callback.lock, flags);
	ok = tx->callback.seen && tx->callback.result == DMA_TRANS_NOERROR &&
	     !tx->callback.residue;
	spin_unlock_irqrestore(&tx->callback.lock, flags);
	return ok;
}

static bool asr_tx_wait_dma(struct asr_audio_tx *tx, u64 deadline_ns,
			    bool interruptible, int *wait_error)
{
	for (;;) {
		u64 now = ktime_get_ns();
		u64 left;
		long waited;
		unsigned long slice;

		if (completion_done(&tx->callback.complete))
			return true;
		if (now >= deadline_ns)
			return false;
		left = deadline_ns - now;
		slice = min_t(unsigned long, nsecs_to_jiffies(left),
			      msecs_to_jiffies(100));
		if (!slice)
			slice = 1;
		waited = interruptible ?
			wait_for_completion_interruptible_timeout(&tx->callback.complete, slice) :
			wait_for_completion_timeout(&tx->callback.complete, slice);
		if (waited < 0) {
			*wait_error = (int)waited;
			return false;
		}
	}
}

static void asr_tx_quarantine(struct asr_audio_tx *tx, u32 frames,
			      u32 hardware, u32 reason)
{
	unsigned long flags;
	if (!tx->quarantine_pin) {
		tx->quarantine_pin = true;
		tx->quarantined = true;
		kref_get(&tx->ref);
		get_device(&tx->pdev->dev);
		if (tx->dma_dev)
			get_device(tx->dma_dev);
		__module_get(THIS_MODULE);
	}
	spin_lock_irqsave(&tx->status_lock, flags);
	tx->status.state = ASR_AUDIO_TX_STATE_OFFLINE;
	tx->status.result = ASR_AUDIO_TX_RESULT_UNSAFE;
	tx->status.reason = reason;
	tx->status.sent_frames = frames;
	tx->status.hardware_status = hardware;
	spin_unlock_irqrestore(&tx->status_lock, flags);
}

static bool asr_tx_stop_and_prove(struct asr_audio_tx *tx, u32 requested,
				  u32 *sent_frames, u32 *hardware)
{
	u64 deadline = ktime_get_ns() + TX_STOP_TIMEOUT_NS;
	u32 status = asr_tx_hw_read(tx);
	u32 control = TX_ARM | TX_STOP | requested;
	int wait_error = 0;

	if ((status & TX_STATUS_TAG) != TX_STATUS_TAG_VALUE)
		return false;
	if (tx->issued)
		control |= TX_DRAIN_INPUT;
	writel(control, tx->gpio);
	readl(tx->gpio);
	if (tx->issued) {
		/* Finish the submitted descriptor into the PL discard path. */
		if (!asr_tx_wait_dma(tx, deadline, false, &wait_error) ||
		    !asr_tx_callback_ok(tx) ||
		    dma_async_is_tx_complete(tx->channel, tx->cookie, NULL, NULL) != DMA_COMPLETE)
			return false;
		dmaengine_synchronize(tx->channel);
	}

	while (ktime_get_ns() < deadline) {
		if (asr_tx_hw_stable(tx, &status) && !(status & TX_STATUS_FAULT) &&
		    (((status & TX_STATUS_STOPPED_MUTED) &&
		      (status & TX_FRAME_COUNT) <= requested) ||
		     ((status & TX_STATUS_DRAINED_MUTED) &&
		      (status & TX_FRAME_COUNT) == requested)) &&
		    (!tx->issued || asr_tx_dma_idle_stable(tx))) {
			*sent_frames = status & TX_FRAME_COUNT;
			*hardware = status;
			if (tx->issued)
				dev_info(&tx->pdev->dev,
					 "cancel-drain-proven dmacr=%08x dmasr=%08x sent=%u\n",
					 readl(tx->dma_regs + TX_DMA_CR_OFFSET),
					 readl(tx->dma_regs + TX_DMA_SR_OFFSET), *sent_frames);
			return true;
		}
		usleep_range(TX_POLL_US, TX_POLL_US + 500);
	}
	*hardware = status;
	return false;
}

static ssize_t asr_tx_write(struct file *file, const char __user *user,
			    size_t count, loff_t *position)
{
	struct asr_audio_tx *tx = file->private_data;
	struct dma_async_tx_descriptor *descriptor;
	struct scatterlist sg;
	unsigned long flags;
	u32 frames, status = 0, terminal_status = 0, clear_status = 0;
	u32 sent = 0, dma_result = ASR_AUDIO_TX_DMA_NONE;
	u32 reason = ASR_AUDIO_TX_REASON_NONE;
	u64 prepare_deadline, run_deadline;
	bool armed = false, safe = false;
	u32 current_state;
	int wait_error = 0, rc = 0;
	dma_cookie_t cookie;

	if (!count || count > TX_BUFFER_BYTES || count % TX_FRAME_BYTES)
		return -EINVAL;
	frames = count / TX_FRAME_BYTES;
	if (!frames || frames > TX_MAX_FRAMES)
		return -EINVAL;
	(void)position;
	if (mutex_lock_interruptible(&tx->write_lock))
		return -ERESTARTSYS;
	if (tx->removing || tx->quarantined || !tx->channel || !tx->buffer || !tx->gpio) {
		rc = -ENODEV;
		reason = ASR_AUDIO_TX_REASON_DEVICE_OFFLINE;
		goto out_unlock;
	}
	spin_lock_irqsave(&tx->status_lock, flags);
	current_state = tx->status.state;
	spin_unlock_irqrestore(&tx->status_lock, flags);
	if (current_state != ASR_AUDIO_TX_STATE_IDLE) {
		rc = current_state == ASR_AUDIO_TX_STATE_OFFLINE ? -EIO : -EBUSY;
		goto out_unlock;
	}
	asr_tx_status_set(tx, ASR_AUDIO_TX_STATE_PREPARING,
			  ASR_AUDIO_TX_RESULT_NONE, ASR_AUDIO_TX_DMA_NONE,
			  ASR_AUDIO_TX_REASON_NONE, 0, 0);
	spin_lock_irqsave(&tx->status_lock, flags);
	tx->status.requested_frames = frames;
	spin_unlock_irqrestore(&tx->status_lock, flags);
	if (copy_from_user(tx->buffer, user, count)) {
		rc = -EFAULT;
		reason = ASR_AUDIO_TX_REASON_COPY;
		goto safe_unarmed_error;
	}

	/* The PL owns the frame count until it reports a stable terminal snapshot. */
	writel(TX_ARM | frames, tx->gpio);
	readl(tx->gpio);
	armed = true;
	prepare_deadline = ktime_get_ns() + TX_PREPARE_TIMEOUT_NS;
	if (!asr_tx_wait_ready(tx, prepare_deadline, &status)) {
		rc = -ETIMEDOUT;
		reason = ASR_AUDIO_TX_REASON_TX_STATUS;
		goto stop_before_issue;
	}

	reinit_completion(&tx->callback.complete);
	spin_lock_irqsave(&tx->callback.lock, flags);
	tx->callback.seen = false;
	tx->callback.result = DMA_TRANS_ABORTED;
	tx->callback.residue = U32_MAX;
	tx->callback.timestamp_ns = 0;
	spin_unlock_irqrestore(&tx->callback.lock, flags);
	sg_init_table(&sg, 1);
	sg_dma_address(&sg) = tx->dma_address;
	sg_dma_len(&sg) = count;
	descriptor = dmaengine_prep_slave_sg(tx->channel, &sg, 1, DMA_MEM_TO_DEV,
					     DMA_PREP_INTERRUPT | DMA_CTRL_ACK);
	if (!descriptor) {
		rc = -ENOMEM;
		reason = ASR_AUDIO_TX_REASON_DMA_PREPARE;
		goto stop_before_issue;
	}
	descriptor->callback_result = asr_tx_dma_done;
	descriptor->callback_param = tx;
	cookie = dmaengine_submit(descriptor);
	if (dma_submit_error(cookie)) {
		rc = cookie;
		reason = ASR_AUDIO_TX_REASON_DMA_SUBMIT;
		goto stop_before_issue;
	}
	tx->cookie = cookie;
	dma_wmb();
	dma_async_issue_pending(tx->channel);
	tx->issued = true;
	asr_tx_status_set(tx, ASR_AUDIO_TX_STATE_RUNNING,
			  ASR_AUDIO_TX_RESULT_NONE, ASR_AUDIO_TX_DMA_NONE,
			  ASR_AUDIO_TX_REASON_NONE, 0, status);
	run_deadline = ktime_get_ns() +
		div_u64((u64)frames * NSEC_PER_SEC, 48000) + TX_RUN_MARGIN_NS;
	if (!asr_tx_wait_dma(tx, run_deadline, true, &wait_error)) {
		rc = wait_error ? wait_error : -ETIMEDOUT;
		reason = wait_error ? ASR_AUDIO_TX_REASON_SIGNAL : ASR_AUDIO_TX_REASON_DMA_TIMEOUT;
		goto stop_after_issue;
	}
	dma_result = asr_tx_dma_result(tx);
	if (!asr_tx_callback_ok(tx) ||
	    dma_async_is_tx_complete(tx->channel, tx->cookie, NULL, NULL) != DMA_COMPLETE) {
		rc = -EIO;
		reason = ASR_AUDIO_TX_REASON_DMA_CALLBACK;
		goto stop_after_issue;
	}
	/* Completion callback has fired; drain callback execution before using its buffer. */
	dmaengine_synchronize(tx->channel);
	tx->issued = false;
	asr_tx_status_set(tx, ASR_AUDIO_TX_STATE_DRAINING,
			  ASR_AUDIO_TX_RESULT_NONE, dma_result,
			  ASR_AUDIO_TX_REASON_NONE, 0, asr_tx_hw_read(tx));
	if (!asr_tx_wait_terminal(tx, frames,
				  ktime_get_ns() + TX_PREPARE_TIMEOUT_NS, &status)) {
		rc = (status & TX_STATUS_FAULT) || (status & TX_FRAME_COUNT) > frames ?
			-EIO : -ETIMEDOUT;
		reason = (status & TX_STATUS_FAULT) ? ASR_AUDIO_TX_REASON_TX_STATUS :
			 ASR_AUDIO_TX_REASON_FRAME_COUNT;
		goto stop_after_issue;
	}
	sent = status & TX_FRAME_COUNT;
	if (sent != frames) {
		rc = -EIO;
		reason = ASR_AUDIO_TX_REASON_FRAME_COUNT;
		goto stop_after_issue;
	}
	if (!asr_tx_wait_guard(tx, frames, true, &status)) {
		rc = -EIO;
		reason = ASR_AUDIO_TX_REASON_TX_STATUS;
		goto stop_after_issue;
	}
	terminal_status = status;
	if (!asr_tx_clear_and_prove(tx, ktime_get_ns() + TX_PREPARE_TIMEOUT_NS, &clear_status)) {
		rc = -EIO;
		reason = ASR_AUDIO_TX_REASON_UNSAFE_STOP;
		goto unsafe;
	}
	safe = true;
	asr_tx_status_set(tx, ASR_AUDIO_TX_STATE_IDLE,
			  ASR_AUDIO_TX_RESULT_SUCCESS, dma_result,
			  ASR_AUDIO_TX_REASON_NONE, sent, terminal_status);
	rc = count;
	goto out_unlock;

stop_after_issue:
	asr_tx_status_set(tx, ASR_AUDIO_TX_STATE_STOPPING,
			  wait_error ? ASR_AUDIO_TX_RESULT_CANCELLED :
			  (rc == -ETIMEDOUT ? ASR_AUDIO_TX_RESULT_TIMEOUT : ASR_AUDIO_TX_RESULT_ERROR),
			  dma_result, reason, sent, asr_tx_hw_read(tx));
	if (!asr_tx_stop_and_prove(tx, frames, &sent, &status))
		goto unsafe;
	dma_result = tx->issued ? asr_tx_dma_result(tx) : dma_result;
	tx->issued = false;
	if (!asr_tx_wait_guard(tx, sent, status & TX_STATUS_DRAINED_MUTED, &status))
		goto unsafe;
	terminal_status = status;
	if (!asr_tx_clear_and_prove(tx, ktime_get_ns() + TX_PREPARE_TIMEOUT_NS, &clear_status))
		goto unsafe;
	safe = true;
	if (wait_error && (terminal_status & TX_STATUS_DRAINED_MUTED)) {
		asr_tx_status_set(tx, ASR_AUDIO_TX_STATE_IDLE, ASR_AUDIO_TX_RESULT_SUCCESS,
				  dma_result, ASR_AUDIO_TX_REASON_NONE, sent, terminal_status);
		rc = count;
		goto out_unlock;
	}
	asr_tx_status_set(tx, ASR_AUDIO_TX_STATE_IDLE,
			  wait_error ? ASR_AUDIO_TX_RESULT_CANCELLED :
			  (rc == -ETIMEDOUT ? ASR_AUDIO_TX_RESULT_TIMEOUT : ASR_AUDIO_TX_RESULT_ERROR),
			  dma_result, reason, sent, terminal_status);
	if (!rc)
		rc = -EIO;
	goto out_unlock;

stop_before_issue:
	if (armed) {
		writel(TX_ARM | TX_STOP | frames, tx->gpio);
		readl(tx->gpio);
		if (!asr_tx_wait_stopped(tx, frames,
					 ktime_get_ns() + TX_STOP_TIMEOUT_NS, &status) ||
		    (status & TX_FRAME_COUNT))
			goto unsafe;
		if (!asr_tx_wait_guard(tx, 0, false, &status))
			goto unsafe;
		terminal_status = status;
		if (!asr_tx_clear_and_prove(tx, ktime_get_ns() + TX_PREPARE_TIMEOUT_NS,
					    &clear_status))
			goto unsafe;
		safe = true;
	}
safe_unarmed_error:
	if (safe || !armed) {
		asr_tx_status_set(tx, ASR_AUDIO_TX_STATE_IDLE,
				  rc == -ETIMEDOUT ? ASR_AUDIO_TX_RESULT_TIMEOUT :
				  ASR_AUDIO_TX_RESULT_ERROR,
				  dma_result, reason, 0,
				  armed ? terminal_status : status);
		goto out_unlock;
	}

unsafe:
	if (!reason)
		reason = ASR_AUDIO_TX_REASON_UNSAFE_STOP;
	asr_tx_quarantine(tx, sent, status ? status : asr_tx_hw_read(tx), reason);
	rc = -EIO;

out_unlock:
	mutex_unlock(&tx->write_lock);
	return rc;
}

static long asr_tx_ioctl(struct file *file, unsigned int command,
			 unsigned long argument)
{
	struct asr_audio_tx *tx = file->private_data;
	struct asr_audio_tx_status_v1 status;
	unsigned long flags;

	if (command != PLAYBACK_GET_STATUS)
		return -ENOTTY;
	spin_lock_irqsave(&tx->status_lock, flags);
	status = tx->status;
	spin_unlock_irqrestore(&tx->status_lock, flags);
	return copy_to_user((void __user *)argument, &status, sizeof(status)) ?
		-EFAULT : 0;
}

static int asr_tx_open(struct inode *inode, struct file *file)
{
	struct miscdevice *misc = file->private_data;
	struct asr_audio_tx *tx = container_of(misc, struct asr_audio_tx, misc);
	int ret;

	if (atomic_cmpxchg(&tx->opened, 0, 1))
		return -EBUSY;
	if (!kref_get_unless_zero(&tx->ref)) {
		atomic_set(&tx->opened, 0);
		return -ENODEV;
	}
	if (READ_ONCE(tx->removing)) {
		atomic_set(&tx->opened, 0);
		kref_put(&tx->ref, asr_tx_kref_release);
		return -ENODEV;
	}
	file->private_data = tx;
	ret = nonseekable_open(inode, file);
	if (ret) {
		atomic_set(&tx->opened, 0);
		kref_put(&tx->ref, asr_tx_kref_release);
		return ret;
	}
	return 0;
}

static int asr_tx_release(struct inode *inode, struct file *file)
{
	struct asr_audio_tx *tx = file->private_data;
	atomic_set(&tx->opened, 0);
	kref_put(&tx->ref, asr_tx_kref_release);
	return 0;
}

static const struct file_operations asr_tx_fops = {
	.owner = THIS_MODULE,
	.open = asr_tx_open,
	.release = asr_tx_release,
	.write = asr_tx_write,
	.unlocked_ioctl = asr_tx_ioctl,
	.compat_ioctl = compat_ptr_ioctl,
	.llseek = noop_llseek,
};

static bool asr_tx_validate_provider(struct device_node *consumer)
{
	struct device_node *root, *other, *child;
	struct of_phandle_args provider, irqspec;
	struct resource resource;
	u32 value;
	int count = 0, ret = -EINVAL;
	bool valid_channel = false;

	root = of_find_node_by_path("/");
	if (!root || of_property_count_strings(root, "compatible") != 1 ||
	    !of_device_is_compatible(root, "xlnx,zynq-7000"))
		goto out_root;
	other = of_find_compatible_node(of_node_get(consumer), NULL, TX_COMPATIBLE);
	if (other) {
		of_node_put(other);
		goto out_root;
	}
	if (of_address_to_resource(consumer, 0, &resource) ||
	    resource.start != TX_GPIO_BASE || resource_size(&resource) != TX_WINDOW_BYTES ||
	    of_property_match_string(consumer, "reg-names", "control") != 0 ||
	    of_property_match_string(consumer, "dma-names", "mm2s") != 0 ||
	    of_count_phandle_with_args(consumer, "dmas", "#dma-cells") != 1 ||
	    of_parse_phandle_with_args(consumer, "dmas", "#dma-cells", 0, &provider))
		goto out_root;
	if (provider.args_count != 1 || provider.args[0] != 0 ||
	    !of_device_is_compatible(provider.np, TX_DMA_COMPATIBLE) ||
	    of_address_to_resource(provider.np, 0, &resource) ||
	    resource.start != TX_DMA_BASE || resource_size(&resource) != TX_WINDOW_BYTES ||
	    of_property_read_u32(provider.np, "xlnx,addrwidth", &value) || value != 32 ||
	    of_property_read_u32(provider.np, "xlnx,sg-length-width", &value) || value != 23 ||
	    !of_property_read_bool(provider.np, "xlnx,include-sg") ||
	    of_property_read_bool(provider.np, "xlnx,include-dre") ||
	    of_property_count_strings(provider.np, "clock-names") != 3 ||
	    of_property_match_string(provider.np, "clock-names", "m_axi_sg_aclk") != 0 ||
	    of_property_match_string(provider.np, "clock-names", "m_axi_mm2s_aclk") != 1 ||
	    of_property_match_string(provider.np, "clock-names", "s_axi_lite_aclk") != 2)
		goto out_provider;
	for_each_available_child_of_node(provider.np, child) {
		if (!of_device_is_compatible(child, TX_DMA_CHANNEL_COMPATIBLE) ||
		    of_property_read_u32(child, "xlnx,datawidth", &value) || value != 32 ||
		    of_property_read_u32(child, "dma-channels", &value) || value != 1 ||
		    of_property_read_bool(child, "xlnx,include-dre") ||
		    of_irq_parse_one(child, 0, &irqspec)) {
			of_node_put(child);
			goto out_provider;
		}
		valid_channel = irqspec.args_count == 3 && irqspec.args[0] == 0 &&
			irqspec.args[1] == TX_DMA_SPI && irqspec.args[2] == 4;
		of_node_put(irqspec.np);
		count++;
		if (!valid_channel) {
			of_node_put(child);
			goto out_provider;
		}
	}
	if (count != 1 || !valid_channel)
		goto out_provider;
	ret = 0;
out_provider:
	of_node_put(provider.np);
out_root:
	if (root)
		of_node_put(root);
	return ret == 0;
}

static void asr_tx_release_resources(struct asr_audio_tx *tx)
{
	if (tx->buffer && tx->dma_dev)
		dma_free_coherent(tx->dma_dev, tx->buffer_bytes, tx->buffer, tx->dma_address);
	if (tx->channel)
		dma_release_channel(tx->channel);
	if (tx->dma_dev)
		put_device(tx->dma_dev);
	if (tx->gpio)
		iounmap(tx->gpio);
	if (tx->dma_regs)
		iounmap(tx->dma_regs);
	if (tx->gpio_region)
		release_mem_region(tx->gpio_region->start, resource_size(tx->gpio_region));
	tx->buffer = NULL;
	tx->channel = NULL;
	tx->dma_dev = NULL;
	tx->gpio = NULL;
	tx->dma_regs = NULL;
	tx->gpio_region = NULL;
}

static void asr_tx_kref_release(struct kref *ref)
{
	struct asr_audio_tx *tx = container_of(ref, struct asr_audio_tx, ref);
	kfree(tx);
}

static int asr_tx_probe(struct platform_device *pdev)
{
	struct asr_audio_tx *tx;
	struct resource *resource;
	u32 hardware = 0;
	int ret;

	if (!pdev->dev.of_node || !asr_tx_validate_provider(pdev->dev.of_node))
		return -EINVAL;
	tx = kzalloc(sizeof(*tx), GFP_KERNEL);
	if (!tx)
		return -ENOMEM;
	tx->pdev = pdev;
	kref_init(&tx->ref);
	mutex_init(&tx->write_lock);
	spin_lock_init(&tx->status_lock);
	spin_lock_init(&tx->callback.lock);
	init_completion(&tx->callback.complete);
	atomic_set(&tx->opened, 0);
	tx->status.version = ASR_AUDIO_TX_STATUS_VERSION;
	tx->status.state = ASR_AUDIO_TX_STATE_IDLE;
	tx->buffer_bytes = TX_BUFFER_BYTES;
	resource = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!resource || resource->start != TX_GPIO_BASE ||
	    resource_size(resource) != TX_WINDOW_BYTES) {
		ret = -EINVAL;
		goto fail;
	}
	tx->gpio_region = request_mem_region(resource->start, resource_size(resource),
					     "asr_audio_tx");
	if (!tx->gpio_region) {
		ret = -EBUSY;
		goto fail;
	}
	tx->gpio = ioremap(resource->start, resource_size(resource));
	if (!tx->gpio) {
		ret = -ENOMEM;
		goto fail;
	}
	{
		struct device_node *provider = of_parse_phandle(pdev->dev.of_node,
								 "dmas", 0);
		if (!provider) {
			ret = -EINVAL;
			goto fail;
		}
		tx->dma_regs = of_iomap(provider, 0);
		of_node_put(provider);
		if (!tx->dma_regs) {
			ret = -ENOMEM;
			goto fail;
		}
	}
	tx->channel = dma_request_chan(&pdev->dev, "mm2s");
	if (IS_ERR(tx->channel)) {
		ret = PTR_ERR(tx->channel);
		tx->channel = NULL;
		goto fail;
	}
	tx->dma_dev = dmaengine_get_dma_device(tx->channel);
	if (!tx->dma_dev) {
		ret = -ENODEV;
		goto fail;
	}
	get_device(tx->dma_dev);
	tx->buffer = dma_alloc_coherent(tx->dma_dev, tx->buffer_bytes,
					&tx->dma_address, GFP_KERNEL);
	if (!tx->buffer) {
		ret = -ENOMEM;
		goto fail;
	}
	if (!IS_ALIGNED(tx->dma_address, 8) || upper_32_bits(tx->dma_address)) {
		ret = -ERANGE;
		goto fail;
	}
	/* The DMA provider may enable FCLK only after the overlay binds. */
	if (!asr_tx_wait_ready(tx, ktime_get_ns() + TX_PREPARE_TIMEOUT_NS, &hardware)) {
		ret = -ETIMEDOUT;
		goto fail;
	}
	if (hardware & (TX_STATUS_DRAINED_MUTED | TX_STATUS_STOPPED_MUTED)) {
		ret = -EBUSY;
		goto fail;
	}
	tx->misc.minor = MISC_DYNAMIC_MINOR;
	tx->misc.name = "asr-playback";
	tx->misc.fops = &asr_tx_fops;
	tx->misc.mode = 0600;
	platform_set_drvdata(pdev, tx);
	ret = misc_register(&tx->misc);
	if (ret)
		goto fail;
	tx->misc_registered = true;
	dev_info(&pdev->dev,
		 "registered /dev/asr-playback SG MM2S addr=%pad max_frames=%u\n",
		 &tx->dma_address, TX_MAX_FRAMES);
	return 0;
fail:
	asr_tx_release_resources(tx);
	kref_put(&tx->ref, asr_tx_kref_release);
	return ret;
}

static void asr_tx_remove(struct platform_device *pdev)
{
	struct asr_audio_tx *tx = platform_get_drvdata(pdev);

	if (!tx)
		return;
	WRITE_ONCE(tx->removing, true);
	if (tx->misc_registered) {
		misc_deregister(&tx->misc);
		tx->misc_registered = false;
	}
	mutex_lock(&tx->write_lock);
	if (!tx->quarantined)
		asr_tx_release_resources(tx);
	mutex_unlock(&tx->write_lock);
	platform_set_drvdata(pdev, NULL);
	if (tx->quarantined)
		return;
	kref_put(&tx->ref, asr_tx_kref_release);
}

static const struct of_device_id asr_tx_of_match[] = {
	{ .compatible = TX_COMPATIBLE },
	{ }
};
MODULE_DEVICE_TABLE(of, asr_tx_of_match);

static struct platform_driver asr_tx_driver = {
	.probe = asr_tx_probe,
	.remove = asr_tx_remove,
	.driver = {
		.name = "asr-audio-tx",
		.of_match_table = asr_tx_of_match,
	},
};
module_platform_driver(asr_tx_driver);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Navigator fixed WAV SG MM2S TX qualification driver");
