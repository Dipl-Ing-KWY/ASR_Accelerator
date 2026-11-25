// SPDX-License-Identifier: GPL-2.0
/* Isolated synthetic Audio SG board probe; no production UAPI. */
#include <linux/completion.h>
#include <linux/delay.h>
#include <linux/dmaengine.h>
#include <linux/dma-mapping.h>
#include <linux/err.h>
#include <linux/interrupt.h>
#include <linux/hrtimer.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/ioport.h>
#include <linux/ktime.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/scatterlist.h>
#include <linux/spinlock.h>
#include <linux/string.h>
#include <linux/utsname.h>
#include <linux/workqueue.h>
#include "asr_audio_period.h"
#include "asr_audio_sg_board_generated.h"

#define RX_CR 0x30
#define RX_SR 0x34
#define RX_CURDESC 0x38
#define RX_TAILDESC 0x40
#define CR_RUN BIT(0)
#define CR_RESET BIT(2)
#define SR_HALTED BIT(0)
#define SR_IDLE BIT(1)
#define SR_SG BIT(3)
#define SR_ERRORS 0x770
#define SR_IRQS (BIT(12) | BIT(13) | BIT(14))
#define TIMEOUT_US 2000000
#define TIMEOUT_MS 2000

static bool enable;
module_param(enable, bool, 0400);
static bool allow_synthetic;
module_param(allow_synthetic, bool, 0400);
static char *run_id;
module_param(run_id, charp, 0400);
static int result = -EINPROGRESS;
module_param(result, int, 0444);
static bool completed, safe, quarantine;
module_param(completed, bool, 0444);
module_param(safe, bool, 0444);
module_param(quarantine, bool, 0444);

struct probe_state;
struct cb_state {
	struct completion done;
	struct asr_audio_period_id id;
	dma_cookie_t cookie;
	dma_addr_t descriptor;
	enum dmaengine_tx_result result;
	u32 residue, cr, sr;
	enum dma_status tx_status;
	u64 capture_ns;
	bool valid;
	u32 batch, core_rc;
	struct probe_state *owner;
};
struct probe_state {
	struct platform_device *consumer;
	struct device *dma_dev;
	struct dma_chan *rx;
	void __iomem *dma_regs, *gpio;
	struct resource *gpio_region;
	int irq;
	u8 *buffer[ASR_AUDIO_SG_SLOT_COUNT];
	dma_addr_t dma[ASR_AUDIO_SG_SLOT_COUNT];
	struct cb_state cb[ASR_AUDIO_SG_SLOT_COUNT];
	struct asr_audio_period_state period;
	struct asr_audio_period_slot slots[ASR_AUDIO_SG_SLOT_COUNT];
	spinlock_t lock;
	bool dma_touched, quarantine, pinned, offline;
	u64 epoch;
	u32 batch, callback_count;
	struct hrtimer timer;
};
static struct probe_state p;
static void probe_worker(struct work_struct *work);
static DECLARE_WORK(probe_work, probe_worker);

static bool valid_id(const char *s)
{
	size_t i, n;
	if (!s) return false;
	n = strlen(s);
	if (n < 8 || n > 32) return false;
	for (i = 0; i < n; i++)
		if (!((s[i] >= 'a' && s[i] <= 'z') || (s[i] >= 'A' && s[i] <= 'Z') ||
		      (s[i] >= '0' && s[i] <= '9') || s[i] == '_')) return false;
	return true;
}

static int validate_dt(struct device_node **out, int *irq)
{
	struct device_node *root, *n, *other, *child;
	struct of_phandle_args a;
	struct resource r;
	u32 val;
	const char *str;
	int ret = -EINVAL, channels = 0;
	root = of_find_node_by_path("/");
	if (!root || of_property_count_strings(root, "compatible") != 1 ||
	    !of_device_is_compatible(root, "xlnx,zynq-7000")) goto root_out;
	n = of_find_compatible_node(NULL, NULL, "asr,navigator-audio-sg-test-v1");
	if (!n) goto root_out;
	other = of_find_compatible_node(of_node_get(n), NULL, "asr,navigator-audio-sg-test-v1");
	if (other) { of_node_put(other); goto node_out; }
	if (of_property_read_string(n, "firmware-name", &str) || strcmp(str, ASR_AUDIO_SG_FIRMWARE_NAME) ||
	    of_property_read_string(n, "asr,profile-id", &str) || strcmp(str, ASR_AUDIO_SG_PROFILE_ID) ||
	    of_property_read_string(n, "asr,profile-sha256", &str) || strcmp(str, ASR_AUDIO_SG_PROFILE_SHA256) ||
	    of_property_read_u32(n, "asr,build-id", &val) || val != ASR_AUDIO_SG_BUILD_ID ||
	    of_address_to_resource(n, 0, &r) || r.start != ASR_AUDIO_SG_GPIO_BASE ||
	    resource_size(&r) != ASR_AUDIO_SG_WINDOW_BYTES ||
	    of_property_match_string(n, "reg-names", "fixture") != 0 ||
	    !of_address_to_resource(n, 1, &r) ||
	    of_property_match_string(n, "dma-names", "s2mm") != 0 ||
	    of_count_phandle_with_args(n, "dmas", "#dma-cells") != 1 ||
	    of_parse_phandle_with_args(n, "dmas", "#dma-cells", 0, &a)) goto node_out;
	if (a.args_count != 1 || a.args[0] != 1 || !of_device_is_compatible(a.np, "xlnx,axi-dma-1.00.a") ||
	    of_address_to_resource(a.np, 0, &r) || r.start != ASR_AUDIO_SG_DMA_BASE ||
	    resource_size(&r) != ASR_AUDIO_SG_WINDOW_BYTES ||
	    of_property_read_u32(a.np, "xlnx,addrwidth", &val) || val != 32 ||
	    of_property_read_u32(a.np, "xlnx,sg-length-width", &val) || val != 16 ||
	    !of_property_read_bool(a.np, "xlnx,include-sg")) goto provider_out;
	for_each_available_child_of_node(a.np, child) {
		struct of_phandle_args irqspec;
		if (!of_device_is_compatible(child, "xlnx,axi-dma-s2mm-channel") ||
		    of_property_read_u32(child, "xlnx,datawidth", &val) || val != 32 ||
		    of_property_read_bool(child, "xlnx,include-dre") || of_irq_parse_one(child, 0, &irqspec)) {
			of_node_put(child); goto provider_out;
		}
		if (irqspec.args_count != 3 || irqspec.args[0] != 0 || irqspec.args[1] != ASR_AUDIO_SG_AUDIO_SPI || irqspec.args[2] != 4) {
			of_node_put(irqspec.np); of_node_put(child); goto provider_out;
		}
		of_node_put(irqspec.np);
		*irq = of_irq_get(child, 0);
		channels++;
	}
	if (channels != 1 || *irq <= 0) goto provider_out;
	*out = of_node_get(n); ret = 0;
provider_out:
	of_node_put(a.np);
node_out:
	of_node_put(n);
root_out:
	of_node_put(root);
	return ret;
}

static void done_cb(void *arg, const struct dmaengine_result *res)
{
	struct cb_state *cb = arg;
	struct asr_audio_period_event ev = { };
	unsigned long flags;
	cb->valid = !!res;
	cb->result = res ? res->result : DMA_TRANS_ABORTED;
	cb->residue = res ? res->residue : ASR_AUDIO_SG_PERIOD_BYTES + 1;
	cb->capture_ns = ktime_get_ns();
	cb->cr = readl(cb->owner->dma_regs + RX_CR);
	cb->sr = readl(cb->owner->dma_regs + RX_SR);
	cb->tx_status = dma_async_is_tx_complete(cb->owner->rx, cb->cookie, NULL, NULL);
	ev.id = cb->id; ev.cookie = cb->cookie;
	if (res && res->result == DMA_TRANS_NOERROR && res->residue <= ASR_AUDIO_SG_PERIOD_BYTES) {
		ev.outcome = ASR_AUDIO_PERIOD_EVENT_OK;
		ev.actual_bytes = ASR_AUDIO_SG_PERIOD_BYTES - res->residue;
	} else {
		ev.outcome = ASR_AUDIO_PERIOD_EVENT_ERROR;
		ev.raw_status = res ? res->result : DMA_TRANS_ABORTED;
	}
	spin_lock_irqsave(&cb->owner->lock, flags);
	cb->core_rc = asr_audio_period_complete(&cb->owner->period, &ev, ktime_get_ns());
	cb->owner->callback_count++;
	spin_unlock_irqrestore(&cb->owner->lock, flags);
	pr_info("ASR_P3005_SG %s CALLBACK epoch=%llu batch=%u slot=%u sequence=%llu cookie=%d valid=%u result=%d residue=%u actual=%u tx_status=%u cr=0x%08x sr=0x%08x core_rc=%u capture_ns=%llu t_ns=%llu\n",
		run_id, (unsigned long long)cb->id.capture_epoch, cb->batch, cb->id.slot,
		(unsigned long long)cb->id.sequence, cb->cookie, cb->valid, cb->result, cb->residue,
		cb->residue <= ASR_AUDIO_SG_PERIOD_BYTES ? ASR_AUDIO_SG_PERIOD_BYTES - cb->residue : 0,
		cb->tx_status, cb->cr, cb->sr, cb->core_rc, (unsigned long long)cb->capture_ns,
		(unsigned long long)ktime_get_ns());
	complete(&cb->done);
}

static bool stop_and_prove(void)
{
	u32 value, cr, sr;
	int ret, poll;
	ret = dmaengine_terminate_sync(p.rx);
	poll = readl_poll_timeout(p.dma_regs + RX_CR, value,
		!(value & (CR_RUN | CR_RESET)) && (readl(p.dma_regs + RX_SR) & SR_HALTED), 100, 1000000);
	cr = readl(p.dma_regs + RX_CR); sr = readl(p.dma_regs + RX_SR);
	pr_info("ASR_P3005_SG %s STOP_RAW epoch=%llu terminate_rc=%d cr=0x%08x sr=0x%08x t_ns=%llu\n",
		run_id, (unsigned long long)p.epoch, ret, cr, sr, (unsigned long long)ktime_get_ns());
	return !ret && !poll && !(cr & (CR_RUN | CR_RESET)) && (sr & SR_HALTED) && (sr & SR_SG) && !(sr & SR_ERRORS);
}

static bool reset_source(void)
{
	u32 before, asserted, released;
	before = readl(p.gpio + ASR_AUDIO_SG_GPIO_STATUS);
	if ((before & ASR_AUDIO_SG_FIXTURE_MASK) != ASR_AUDIO_SG_FIXTURE_ID) return false;
	writel(ASR_AUDIO_SG_CTRL_RESET, p.gpio + ASR_AUDIO_SG_GPIO_CTRL);
	udelay(10);
	asserted = readl(p.gpio + ASR_AUDIO_SG_GPIO_STATUS);
	writel(0, p.gpio + ASR_AUDIO_SG_GPIO_CTRL);
	released = readl(p.gpio + ASR_AUDIO_SG_GPIO_STATUS);
	pr_info("ASR_P3005_SG %s RESET epoch=%llu initial=%u before=0x%08x asserted=0x%08x released=0x%08x dma_stopped=1 t_ns=%llu\n",
		run_id, (unsigned long long)p.epoch, p.epoch == 0, before, asserted, released, (unsigned long long)ktime_get_ns());
	return (asserted & ASR_AUDIO_SG_FIXTURE_MASK) == ASR_AUDIO_SG_FIXTURE_ID &&
		(asserted & ASR_AUDIO_SG_STATUS_RESET) &&
		!(asserted & (ASR_AUDIO_SG_STATUS_BUSY | ASR_AUDIO_SG_STATUS_DONE | ASR_AUDIO_SG_STATUS_FAULT |
			      ASR_AUDIO_SG_STATUS_TVALID | ASR_AUDIO_SG_STATUS_ACCEPTED_GO |
			      ASR_AUDIO_SG_STATUS_BEATS_MASK | ASR_AUDIO_SG_STATUS_PACKETS_MASK)) &&
		(asserted & ASR_AUDIO_SG_STATUS_QUIESCENT) &&
		(released & ASR_AUDIO_SG_FIXTURE_MASK) == ASR_AUDIO_SG_FIXTURE_ID &&
		!(released & (ASR_AUDIO_SG_STATUS_RESET | ASR_AUDIO_SG_STATUS_BUSY | ASR_AUDIO_SG_STATUS_DONE |
			      ASR_AUDIO_SG_STATUS_FAULT | ASR_AUDIO_SG_STATUS_TVALID | ASR_AUDIO_SG_STATUS_ACCEPTED_GO)) &&
		(released & ASR_AUDIO_SG_STATUS_QUIESCENT) &&
		!(released & (ASR_AUDIO_SG_STATUS_BEATS_MASK | ASR_AUDIO_SG_STATUS_PACKETS_MASK));
}

static u32 sample_word(u8 seed, u8 seq, u32 i)
{
	u32 raw = ((u32)seed << 16) | ((u32)seq << 8) | i;
	if (i & 1) raw ^= 0x800000;
	return raw | ((raw & 0x800000) ? 0xff000000 : 0);
}

static bool check_slot(u32 slot, bool payload, u8 seed, u8 seq)
{
	u32 i;
	for (i = 0; i < ASR_AUDIO_SG_ALLOCATION_BYTES; i++) {
		u8 expected = 0xa0 + slot;
		if (payload && i >= ASR_AUDIO_SG_GUARD_BYTES &&
		    i < ASR_AUDIO_SG_GUARD_BYTES + ASR_AUDIO_SG_PERIOD_BYTES) {
			u32 n = i - ASR_AUDIO_SG_GUARD_BYTES;
			expected = (u8)(sample_word(seed, seq, n / 4) >> ((n % 4) * 8));
		} else if (!payload && slot != 3 && i >= ASR_AUDIO_SG_GUARD_BYTES &&
			   i < ASR_AUDIO_SG_GUARD_BYTES + ASR_AUDIO_SG_PERIOD_BYTES) expected = 0xc0 + slot;
		if (p.buffer[slot][i] != expected) return false;
	}
	return true;
}

static int wait_batch(struct cb_state *a, struct cb_state *b)
{
	struct cb_state *cbs[] = { a, b };
	u32 i;
	for (i = 0; i < 2; i++) {
		struct cb_state *cb = cbs[i];
		if (!wait_for_completion_timeout(&cb->done, msecs_to_jiffies(TIMEOUT_MS))) return -ETIMEDOUT;
		if (!cb->valid || cb->result != DMA_TRANS_NOERROR || cb->residue != 0 ||
		    cb->tx_status != DMA_COMPLETE || cb->core_rc != ASR_AUDIO_PERIOD_RC_OK) return -EIO;
	}
	return 0;
}

/* Caller proves the previous batch fully idle/drained before submitting either entry. */
static int stage_batch(u32 first, u32 second, bool expect_stalled)
{
	u32 indices[] = { first, second }, i, cr, sr, tail;
	unsigned long flags;
	cr = readl(p.dma_regs + RX_CR); sr = readl(p.dma_regs + RX_SR);
	if ((cr & CR_RESET) || !(sr & SR_SG) || !(sr & (SR_HALTED | SR_IDLE)) ||
	    (sr & (SR_ERRORS | SR_IRQS))) return -EIO;
	for (i = 0; i < 2; i++) {
		struct cb_state *cb = &p.cb[indices[i]];
		struct dma_async_tx_descriptor *desc;
		struct scatterlist sg;
		struct asr_audio_period_slot_view slot;
		dma_cookie_t cookie;
		enum asr_audio_period_rc rc;
		spin_lock_irqsave(&p.lock, flags);
		rc = asr_audio_period_observe_slot(&p.period, indices[i], &slot);
		if (rc == ASR_AUDIO_PERIOD_RC_OK && slot.state == ASR_AUDIO_PERIOD_SLOT_AVAILABLE && !slot.descriptor_ref) {
			memset(p.buffer[indices[i]] + ASR_AUDIO_SG_GUARD_BYTES, 0xc0 + indices[i], ASR_AUDIO_SG_PERIOD_BYTES);
			memset(cb, 0, sizeof(*cb)); init_completion(&cb->done); cb->owner = &p; cb->batch = p.batch;
			rc = asr_audio_period_queue(&p.period, indices[i], ktime_get_ns(), &cb->id);
		} else rc = ASR_AUDIO_PERIOD_RC_BUSY;
		spin_unlock_irqrestore(&p.lock, flags);
		if (rc != ASR_AUDIO_PERIOD_RC_OK) return -EIO;
		sg_init_table(&sg, 1);
		sg_dma_address(&sg) = p.dma[indices[i]] + ASR_AUDIO_SG_GUARD_BYTES;
		sg_dma_len(&sg) = ASR_AUDIO_SG_PERIOD_BYTES;
		p.dma_touched = true;
		desc = dmaengine_prep_slave_sg(p.rx, &sg, 1, DMA_DEV_TO_MEM, DMA_PREP_INTERRUPT | DMA_CTRL_ACK);
		if (!desc) return -EIO;
		/* phys is only inspected before submit transfers descriptor ownership. */
		cb->descriptor = desc->phys;
		if (!cb->descriptor || cb->descriptor > 0x3fffffc0ULL || !IS_ALIGNED(cb->descriptor, 64)) {
			WRITE_ONCE(p.quarantine, true); return -ERANGE;
		}
		desc->callback_result = done_cb; desc->callback_param = cb;
		cookie = dmaengine_submit(desc);
		if (dma_submit_error(cookie)) { WRITE_ONCE(p.quarantine, true); return cookie; }
		cb->cookie = cookie;
		spin_lock_irqsave(&p.lock, flags);
		rc = asr_audio_period_bind_cookie(&p.period, &cb->id, cookie, ktime_get_ns());
		spin_unlock_irqrestore(&p.lock, flags);
		if (rc != ASR_AUDIO_PERIOD_RC_OK) return -EIO;
		pr_info("ASR_P3005_SG %s QUEUE epoch=%llu batch=%u slot=%u sequence=%llu allocation_generation=%llu cookie=%d bd_dma=0x%08x payload_dma=0x%08x bytes=%u t_ns=%llu\n",
			run_id, (unsigned long long)cb->id.capture_epoch, cb->batch, cb->id.slot,
			(unsigned long long)cb->id.sequence, (unsigned long long)cb->id.allocation_generation,
			cb->cookie, lower_32_bits(cb->descriptor), lower_32_bits(p.dma[indices[i]] + ASR_AUDIO_SG_GUARD_BYTES),
			ASR_AUDIO_SG_PERIOD_BYTES, (unsigned long long)ktime_get_ns());
	}
	for (i = 0; i < 2; i++) {
		enum asr_audio_period_rc rc;
		spin_lock_irqsave(&p.lock, flags);
		rc = asr_audio_period_device(&p.period, &p.cb[indices[i]].id, ktime_get_ns());
		spin_unlock_irqrestore(&p.lock, flags);
		if (rc != ASR_AUDIO_PERIOD_RC_OK) return -EIO;
	}
	if (p.cb[first].descriptor == p.cb[second].descriptor) return -EIO;
	dma_wmb();
	dma_async_issue_pending(p.rx);
	cr = readl(p.dma_regs + RX_CR); sr = readl(p.dma_regs + RX_SR); tail = readl(p.dma_regs + RX_TAILDESC);
	pr_info("ASR_P3005_SG %s ARM epoch=%llu batch=%u count=2 cr=0x%08x sr=0x%08x curdesc=0x%08x taildesc=0x%08x head_bd=0x%08x tail_bd=0x%08x source_status=0x%08x initial_source=%u t_ns=%llu\n",
		run_id, (unsigned long long)p.epoch, p.batch, cr, sr, readl(p.dma_regs + RX_CURDESC), tail,
		lower_32_bits(p.cb[first].descriptor), lower_32_bits(p.cb[second].descriptor),
		readl(p.gpio + ASR_AUDIO_SG_GPIO_STATUS), !expect_stalled, (unsigned long long)ktime_get_ns());
	if (!(cr & CR_RUN) || (cr & CR_RESET) || (cr & (BIT(12) | BIT(14))) != (BIT(12) | BIT(14)) ||
	    ((cr >> 16) & 0xff) != 2 || !(sr & SR_SG) || (sr & (SR_HALTED | SR_ERRORS)) ||
	    tail != lower_32_bits(p.cb[second].descriptor)) return -EIO;
	if (!expect_stalled && (sr & SR_IDLE)) return -EIO;
	return 0;
}

static bool batch_drained(void)
{
	u32 sr;
	synchronize_irq(p.irq);
	dmaengine_synchronize(p.rx);
	sr = readl(p.dma_regs + RX_SR);
	pr_info("ASR_P3005_SG %s DRAIN sr=0x%08x t_ns=%llu\n", run_id, sr, (unsigned long long)ktime_get_ns());
	return (sr & (SR_SG | SR_IDLE)) == (SR_SG | SR_IDLE) && !(sr & (SR_HALTED | SR_ERRORS | SR_IRQS));
}

static void encode_hex(char *dst, const u8 *src, size_t n)
{
	static const char hex[] = "0123456789abcdef";
	size_t i;
	for (i = 0; i < n; i++) { dst[2*i] = hex[src[i] >> 4]; dst[2*i+1] = hex[src[i] & 15]; }
	dst[2*n] = '\0';
}

static void dump_unused(const char *point)
{
	char hex[ASR_AUDIO_SG_ALLOCATION_BYTES * 2 + 1];
	encode_hex(hex, p.buffer[3], ASR_AUDIO_SG_ALLOCATION_BYTES);
	pr_info("ASR_P3005_SG %s UNUSED point=%s slot=3 offset=0 bytes=%u hex=%s t_ns=%llu\n",
		run_id, point, ASR_AUDIO_SG_ALLOCATION_BYTES, hex, (unsigned long long)ktime_get_ns());
}

static void dump_lease(const struct asr_audio_period_lease *lease)
{
	char hex[ASR_AUDIO_SG_PERIOD_BYTES * 2 + 1];
	u32 slot = lease->key.period.slot;
	encode_hex(hex, p.buffer[slot] + ASR_AUDIO_SG_GUARD_BYTES, ASR_AUDIO_SG_PERIOD_BYTES);
	pr_info("ASR_P3005_SG %s DATA epoch=%llu batch=%u slot=%u sequence=%llu lease_serial=%llu offset=0 bytes=%u hex=%s t_ns=%llu\n",
		run_id, (unsigned long long)lease->key.period.capture_epoch, p.batch, slot,
		(unsigned long long)lease->key.period.sequence, (unsigned long long)lease->key.serial,
		ASR_AUDIO_SG_PERIOD_BYTES, hex, (unsigned long long)ktime_get_ns());
	encode_hex(hex, p.buffer[slot], ASR_AUDIO_SG_GUARD_BYTES);
	pr_info("ASR_P3005_SG %s GUARD epoch=%llu batch=%u slot=%u sequence=%llu lease_serial=%llu side=pre offset=0 bytes=%u hex=%s t_ns=%llu\n",
		run_id, (unsigned long long)lease->key.period.capture_epoch, p.batch, slot,
		(unsigned long long)lease->key.period.sequence, (unsigned long long)lease->key.serial,
		ASR_AUDIO_SG_GUARD_BYTES, hex, (unsigned long long)ktime_get_ns());
	encode_hex(hex, p.buffer[slot] + ASR_AUDIO_SG_GUARD_BYTES + ASR_AUDIO_SG_PERIOD_BYTES, ASR_AUDIO_SG_GUARD_BYTES);
	pr_info("ASR_P3005_SG %s GUARD epoch=%llu batch=%u slot=%u sequence=%llu lease_serial=%llu side=post offset=%u bytes=%u hex=%s t_ns=%llu\n",
		run_id, (unsigned long long)lease->key.period.capture_epoch, p.batch, slot,
		(unsigned long long)lease->key.period.sequence, (unsigned long long)lease->key.serial,
		ASR_AUDIO_SG_GUARD_BYTES + ASR_AUDIO_SG_PERIOD_BYTES, ASR_AUDIO_SG_GUARD_BYTES,
		hex, (unsigned long long)ktime_get_ns());
}

static int acquire_one(u32 slot, u64 seq, u8 seed, struct asr_audio_period_lease *out)
{
	struct asr_audio_period_lease lease;
	unsigned long flags;
	enum asr_audio_period_rc rc;
	bool payload_ok = true, guard_ok = true, metadata_ok;
	spin_lock_irqsave(&p.lock, flags);
	rc = asr_audio_period_acquire(&p.period, ktime_get_ns(), &lease);
	spin_unlock_irqrestore(&p.lock, flags);
	if (rc != ASR_AUDIO_PERIOD_RC_OK) return -EIO;
	*out = lease; /* preserve the actual claim even if subsequent verification fails */
	metadata_ok = lease.key.period.slot == slot && lease.key.period.capture_epoch == p.epoch &&
	    lease.key.period.sequence == seq && lease.first_sample_index == seq * ASR_AUDIO_SG_PERIOD_SAMPLES &&
	    lease.length_bytes == ASR_AUDIO_SG_PERIOD_BYTES && lease.sample_count == ASR_AUDIO_SG_PERIOD_SAMPLES &&
	    lease.sample_rate_hz == ASR_AUDIO_SG_SAMPLE_RATE_HZ && lease.valid_bits == ASR_AUDIO_SG_VALID_BITS && !lease.flags;
	dma_rmb();
	if (lease.key.period.slot >= ASR_AUDIO_SG_SLOT_COUNT) return -EIO;
	for (u32 i = 0; i < ASR_AUDIO_SG_PERIOD_BYTES; i++)
		if (p.buffer[lease.key.period.slot][ASR_AUDIO_SG_GUARD_BYTES + i] !=
		    (u8)(sample_word(seed, (u8)seq, i / 4) >> ((i % 4) * 8))) payload_ok = false;
	for (u32 i = 0; i < ASR_AUDIO_SG_GUARD_BYTES; i++)
		if (p.buffer[lease.key.period.slot][i] != 0xa0 + lease.key.period.slot ||
		    p.buffer[lease.key.period.slot][ASR_AUDIO_SG_GUARD_BYTES + ASR_AUDIO_SG_PERIOD_BYTES + i] != 0xa0 + lease.key.period.slot) guard_ok = false;
	pr_info("ASR_P3005_SG %s ACQUIRE epoch=%llu batch=%u slot=%u sequence=%llu lease_serial=%llu first_sample_index=%llu sample_count=%u bytes=%llu valid_bits=%u metadata_hz=%u payload_match=%u guard_match=%u t_ns=%llu\n",
		run_id, (unsigned long long)lease.key.period.capture_epoch, p.batch, lease.key.period.slot,
		(unsigned long long)lease.key.period.sequence,
		(unsigned long long)lease.key.serial, (unsigned long long)lease.first_sample_index, lease.sample_count,
		(unsigned long long)lease.length_bytes, lease.valid_bits, lease.sample_rate_hz, payload_ok, guard_ok, (unsigned long long)ktime_get_ns());
	dump_lease(&lease);
	return metadata_ok && payload_ok && guard_ok ? 0 : -EIO;
}

static int release_one(const struct asr_audio_period_lease *lease)
{
	unsigned long flags;
	enum asr_audio_period_rc rc;
	spin_lock_irqsave(&p.lock, flags);
	rc = asr_audio_period_release(&p.period, &lease->key, ktime_get_ns());
	spin_unlock_irqrestore(&p.lock, flags);
	pr_info("ASR_P3005_SG %s RELEASE epoch=%llu slot=%u sequence=%llu lease_serial=%llu core_rc=%u t_ns=%llu\n",
		run_id, (unsigned long long)lease->key.period.capture_epoch, lease->key.period.slot,
		(unsigned long long)lease->key.period.sequence, (unsigned long long)lease->key.serial,
		rc, (unsigned long long)ktime_get_ns());
	return rc == ASR_AUDIO_PERIOD_RC_OK ? 0 : -EIO;
}

static int drain_batch_barrier(u32 a, u32 b)
{
	struct asr_audio_period_view v;
	unsigned long flags;
	enum asr_audio_period_rc ra, rb;
	u32 cr, sr, cur, tail;
	if (!batch_drained()) return -EIO;
	spin_lock_irqsave(&p.lock, flags);
	ra = asr_audio_period_retire_descriptor(&p.period, &p.cb[a].id, ktime_get_ns());
	rb = asr_audio_period_retire_descriptor(&p.period, &p.cb[b].id, ktime_get_ns());
	asr_audio_period_observe(&p.period, &v);
	spin_unlock_irqrestore(&p.lock, flags);
	cr = readl(p.dma_regs + RX_CR); sr = readl(p.dma_regs + RX_SR);
	cur = readl(p.dma_regs + RX_CURDESC); tail = readl(p.dma_regs + RX_TAILDESC);
	pr_info("ASR_P3005_SG %s BARRIER epoch=%llu batch=%u callbacks=2 cr=0x%08x sr=0x%08x curdesc=0x%08x taildesc=0x%08x irq_synced=1 callbacks_synced=1 context_active=0 descriptor_refs=%u lease_refs=%u t_ns=%llu\n",
		run_id, (unsigned long long)p.epoch, p.batch, cr, sr, cur, tail, v.descriptor_refs, v.lease_refs, (unsigned long long)ktime_get_ns());
	return ra == ASR_AUDIO_PERIOD_RC_OK && rb == ASR_AUDIO_PERIOD_RC_OK && !v.descriptor_refs ? 0 : -EIO;
}

static int go(u32 control)
{
	u32 before = readl(p.gpio + ASR_AUDIO_SG_GPIO_STATUS), status;
	pr_info("ASR_P3005_SG %s GO_ISSUE epoch=%llu control=0x%08x t_ns=%llu\n",
		run_id, (unsigned long long)p.epoch, control,
		(unsigned long long)ktime_get_ns());
	writel(control, p.gpio + ASR_AUDIO_SG_GPIO_CTRL);
	if (readl_poll_timeout(p.gpio + ASR_AUDIO_SG_GPIO_STATUS, status,
		(status & ASR_AUDIO_SG_STATUS_ACCEPTED_GO) || (status & ASR_AUDIO_SG_STATUS_FAULT), 100, 100000)) return -ETIMEDOUT;
	pr_info("ASR_P3005_SG %s GO epoch=%llu control=0x%08x before=0x%08x accepted=0x%08x t_ns=%llu\n",
		run_id, (unsigned long long)p.epoch, control, before, status, (unsigned long long)ktime_get_ns());
	return !(status & ASR_AUDIO_SG_STATUS_FAULT) && (status & ASR_AUDIO_SG_STATUS_ACCEPTED_GO) ? 0 : -EIO;
}

static int held_snapshot(const char *point, const struct asr_audio_period_lease *lease, const u8 *snapshot)
{
	char hex[ASR_AUDIO_SG_PERIOD_BYTES * 2 + 1];
	bool ok = check_slot(0, true, 1, 0) && !memcmp(snapshot, p.buffer[0] + ASR_AUDIO_SG_GUARD_BYTES, ASR_AUDIO_SG_PERIOD_BYTES);
	bool unused = check_slot(3, false, 0, 0);
	pr_info("ASR_P3005_SG %s HOLD point=%s held_epoch=1 held_sequence=0 slot=0 lease_serial=%llu held_match=%u guard_match=%u unused_match=%u t_ns=%llu\n",
		run_id, point, (unsigned long long)lease->key.serial, ok, ok, unused, (unsigned long long)ktime_get_ns());
	encode_hex(hex, p.buffer[0] + ASR_AUDIO_SG_GUARD_BYTES, ASR_AUDIO_SG_PERIOD_BYTES);
	pr_info("ASR_P3005_SG %s HELD_DATA point=%s epoch=1 slot=0 sequence=0 lease_serial=%llu offset=0 bytes=%u hex=%s t_ns=%llu\n",
		run_id, point, (unsigned long long)lease->key.serial, ASR_AUDIO_SG_PERIOD_BYTES, hex, (unsigned long long)ktime_get_ns());
	return ok && unused ? 0 : -EIO;
}

static int backpressure(const u8 *held)
{
	u32 status = 0, beats, packets, i;
	int poll;
	poll = readl_poll_timeout(p.gpio + ASR_AUDIO_SG_GPIO_STATUS, status,
		(status & ASR_AUDIO_SG_STATUS_BUSY) && (status & ASR_AUDIO_SG_STATUS_TVALID) &&
		!(status & (ASR_AUDIO_SG_STATUS_DONE | ASR_AUDIO_SG_STATUS_FAULT | ASR_AUDIO_SG_STATUS_TREADY)) &&
		((status & ASR_AUDIO_SG_STATUS_BEATS_MASK) >> ASR_AUDIO_SG_STATUS_BEATS_SHIFT) >= 128 &&
		((status & ASR_AUDIO_SG_STATUS_BEATS_MASK) >> ASR_AUDIO_SG_STATUS_BEATS_SHIFT) < 256,
		100, TIMEOUT_US);
	if (poll) return -ETIMEDOUT;
	beats = (status & ASR_AUDIO_SG_STATUS_BEATS_MASK) >> ASR_AUDIO_SG_STATUS_BEATS_SHIFT;
	packets = (status & ASR_AUDIO_SG_STATUS_PACKETS_MASK) >> ASR_AUDIO_SG_STATUS_PACKETS_SHIFT;
	if (packets < 2 || packets >= 4) return -EIO;
	for (i = 0; i < 2; i++) {
		u32 cur = readl(p.gpio + ASR_AUDIO_SG_GPIO_STATUS);
		bool held_ok = check_slot(0, true, 1, 0) && !memcmp(held, p.buffer[0] + ASR_AUDIO_SG_GUARD_BYTES, ASR_AUDIO_SG_PERIOD_BYTES);
		bool unused_ok = check_slot(3, false, 0, 0);
		if ((cur & ~ASR_AUDIO_SG_STATUS_TREADY) != (status & ~ASR_AUDIO_SG_STATUS_TREADY) ||
		    (cur & ASR_AUDIO_SG_STATUS_TREADY) || READ_ONCE(p.callback_count) != 2 || !held_ok || !unused_ok) return -EIO;
		pr_info("ASR_P3005_SG %s BACKPRESSURE epoch=1 status=0x%08x beats=%u packets=%u callbacks=2 held_slot=0 held_match=1 unused_slot=3 unused_match=1 t_ns=%llu\n",
			run_id, cur, beats, packets, (unsigned long long)ktime_get_ns());
		if (!i) usleep_range(1500, 2000);
	}
	return 0;
}

static int core_run_epoch(void)
{
	unsigned long flags;
	enum asr_audio_period_rc rc;
	spin_lock_irqsave(&p.lock, flags);
	rc = asr_audio_period_run(&p.period, p.epoch, ASR_AUDIO_PERIOD_READY_ALL, ktime_get_ns());
	spin_unlock_irqrestore(&p.lock, flags);
	return rc == ASR_AUDIO_PERIOD_RC_OK ? 0 : -EIO;
}

static int begin_epoch(u64 epoch)
{
	unsigned long flags;
	enum asr_audio_period_rc rc;
	spin_lock_irqsave(&p.lock, flags);
	rc = asr_audio_period_begin_epoch(&p.period, epoch, ktime_get_ns());
	spin_unlock_irqrestore(&p.lock, flags);
	if (rc != ASR_AUDIO_PERIOD_RC_OK) return -EIO;
	p.epoch = epoch;
	return 0;
}

static int stop_epoch(bool final)
{
	struct asr_audio_period_view v;
	unsigned long flags;
	enum asr_audio_period_rc rc;
	u32 status, cr, sr;
	int poll;
	spin_lock_irqsave(&p.lock, flags);
	if (final) rc = asr_audio_period_close(&p.period, ktime_get_ns());
	else rc = asr_audio_period_invalidate(&p.period, p.epoch, ASR_AUDIO_PERIOD_REASON_STOP, 0, ktime_get_ns());
	spin_unlock_irqrestore(&p.lock, flags);
	if (rc != ASR_AUDIO_PERIOD_RC_OK && rc != ASR_AUDIO_PERIOD_RC_DUPLICATE) {
		WRITE_ONCE(p.quarantine, true);
		return -EIO;
	}
	writel((p.epoch == 1 ? ASR_AUDIO_SG_CTRL_EPOCH1_GO4 : ASR_AUDIO_SG_CTRL_EPOCH2_GO2) | ASR_AUDIO_SG_CTRL_STOP,
	       p.gpio + ASR_AUDIO_SG_GPIO_CTRL);
	poll = readl_poll_timeout(p.gpio + ASR_AUDIO_SG_GPIO_STATUS, status,
		(status & ASR_AUDIO_SG_STATUS_QUIESCENT) && !(status & ASR_AUDIO_SG_STATUS_BUSY), 100, 1000000);
	if (poll || (status & ASR_AUDIO_SG_STATUS_FAULT)) {
		WRITE_ONCE(p.quarantine, true);
		return -EIO;
	}
	pr_info("ASR_P3005_SG %s SOURCE_STOP epoch=%llu status=0x%08x t_ns=%llu\n",
		run_id, (unsigned long long)p.epoch, status,
		(unsigned long long)ktime_get_ns());
	if (!stop_and_prove()) {
		WRITE_ONCE(p.quarantine, true);
		return -EIO;
	}
	synchronize_irq(p.irq);
	dmaengine_synchronize(p.rx);
	cr = readl(p.dma_regs + RX_CR); sr = readl(p.dma_regs + RX_SR);
	if ((cr & (CR_RUN | CR_RESET)) || !(sr & SR_HALTED) || !(sr & SR_SG) || (sr & (SR_ERRORS | SR_IRQS))) {
		WRITE_ONCE(p.quarantine, true); return -EIO;
	}
	if (!reset_source()) { WRITE_ONCE(p.quarantine, true); return -EIO; }
	spin_lock_irqsave(&p.lock, flags);
	rc = asr_audio_period_stop_proof(&p.period, p.epoch, ASR_AUDIO_PERIOD_PROOF_ALL, ktime_get_ns());
	asr_audio_period_observe(&p.period, &v);
	spin_unlock_irqrestore(&p.lock, flags);
	cr = readl(p.dma_regs + RX_CR); sr = readl(p.dma_regs + RX_SR);
	status = readl(p.gpio + ASR_AUDIO_SG_GPIO_STATUS);
	pr_info("ASR_P3005_SG %s STOP epoch=%llu terminate_rc=0 cr=0x%08x sr=0x%08x irq_synced=1 callbacks_synced=1 context_active=0 source_status=0x%08x proofs=%u core_phase=%u lease_refs=%u release_allowed=%u t_ns=%llu\n",
		run_id, (unsigned long long)p.epoch, cr, sr, status, v.stop_proofs, v.phase, v.lease_refs, v.release_allowed, (unsigned long long)ktime_get_ns());
	if (rc != ASR_AUDIO_PERIOD_RC_OK || v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE) {
		WRITE_ONCE(p.quarantine, true); return -EIO;
	}
	return 0;
}

static int reacquire_channel(void)
{
	dma_release_channel(p.rx); p.rx = NULL;
	p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
	if (IS_ERR(p.rx)) { int ret = PTR_ERR(p.rx); p.rx = NULL; return ret; }
	if (dmaengine_get_dma_device(p.rx) != p.dma_dev ||
	    !(readl(p.dma_regs + RX_SR) & SR_SG) || !(readl(p.dma_regs + RX_SR) & SR_HALTED) ||
	    (readl(p.dma_regs + RX_SR) & SR_ERRORS) ||
	    (readl(p.dma_regs + RX_CR) & (BIT(12) | BIT(14))) != (BIT(12) | BIT(14))) return -EIO;
	pr_info("ASR_P3005_SG %s REACQUIRE same_device=1 cr=0x%08x sr=0x%08x t_ns=%llu\n",
		run_id, readl(p.dma_regs + RX_CR), readl(p.dma_regs + RX_SR), (unsigned long long)ktime_get_ns());
	return 0;
}

static enum hrtimer_restart supervisor_tick(struct hrtimer *timer)
{
	struct asr_audio_period_view v;
	unsigned long flags;
	spin_lock_irqsave(&p.lock, flags);
	asr_audio_period_tick(&p.period, ktime_get_ns());
	asr_audio_period_observe(&p.period, &v);
	if (v.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE && !READ_ONCE(p.offline)) {
		WRITE_ONCE(p.offline, true); WRITE_ONCE(p.quarantine, true);
		WRITE_ONCE(quarantine, true); WRITE_ONCE(result, -ETIMEDOUT); WRITE_ONCE(completed, true);
		pr_err("ASR_P3005_SG %s OFFLINE epoch=%llu reason=%u proofs=%u t_ns=%llu\n",
			run_id, (unsigned long long)v.capture_epoch, v.reason, v.stop_proofs, (unsigned long long)ktime_get_ns());
	}
	spin_unlock_irqrestore(&p.lock, flags);
	hrtimer_forward_now(timer, ms_to_ktime(10));
	return HRTIMER_RESTART;
}

static void release_resources(void)
{
	u32 i;
	for (i = 0; i < ASR_AUDIO_SG_SLOT_COUNT; i++) if (p.buffer[i]) {
		dma_free_coherent(p.dma_dev, ASR_AUDIO_SG_ALLOCATION_BYTES, p.buffer[i], p.dma[i]);
		p.buffer[i] = NULL;
	}
	if (p.rx) { dma_release_channel(p.rx); p.rx = NULL; }
	if (p.dma_regs) { iounmap(p.dma_regs); p.dma_regs = NULL; }
	if (p.gpio) { iounmap(p.gpio); p.gpio = NULL; }
	if (p.gpio_region) { release_mem_region(ASR_AUDIO_SG_GPIO_BASE, ASR_AUDIO_SG_WINDOW_BYTES); p.gpio_region = NULL; }
	if (p.dma_dev) { put_device(p.dma_dev); p.dma_dev = NULL; }
	if (p.consumer) { put_device(&p.consumer->dev); p.consumer = NULL; }
}

static void probe_worker(struct work_struct *work)
{
	struct asr_audio_period_lease leases[6] = { };
	struct asr_audio_period_id rejected = { };
	struct asr_audio_period_view view;
	u8 held[ASR_AUDIO_SG_PERIOD_BYTES];
	unsigned long flags;
	u32 status;
	const char *stage = "PRECHECK";
	int ret = -EIO;

	if (!reset_source()) { WRITE_ONCE(p.quarantine, true); goto fail; }
	dump_unused("initial");
	stage = "E1_ARM";
	if (begin_epoch(1)) goto fail;
	p.batch = 1;
	if (stage_batch(0, 1, false) || core_run_epoch() || go(ASR_AUDIO_SG_CTRL_EPOCH1_GO4)) goto fail;
	stage = "E1_A";
	if (wait_batch(&p.cb[0], &p.cb[1]) || acquire_one(0, 0, 1, &leases[0]) ||
	    acquire_one(1, 1, 1, &leases[1])) goto fail;
	memcpy(held, p.buffer[0] + ASR_AUDIO_SG_GUARD_BYTES, sizeof(held));
	if (release_one(&leases[1])) goto fail;
	leases[1].key.serial = 0;
	stage = "BACKPRESSURE";
	if (backpressure(held)) goto fail;
	stage = "E1_BARRIER";
	if (drain_batch_barrier(0, 1)) goto fail;
	spin_lock_irqsave(&p.lock, flags);
	ret = asr_audio_period_queue(&p.period, 0, ktime_get_ns(), &rejected);
	spin_unlock_irqrestore(&p.lock, flags);
	pr_info("ASR_P3005_SG %s QUEUE_REJECT epoch=1 slot=0 rc=%d t_ns=%llu\n", run_id, ret, (unsigned long long)ktime_get_ns());
	if (ret != ASR_AUDIO_PERIOD_RC_BUSY) { ret = -EIO; goto fail; }
	ret = -EIO;
	stage = "E1_REQUEUE"; p.batch = 2;
	if (stage_batch(1, 2, true) || wait_batch(&p.cb[1], &p.cb[2]) ||
	    acquire_one(1, 2, 1, &leases[2]) || acquire_one(2, 3, 1, &leases[3])) goto fail;
	if (release_one(&leases[2])) goto fail;
	leases[2].key.serial = 0;
	if (release_one(&leases[3])) goto fail;
	leases[3].key.serial = 0;
	if (readl_poll_timeout(p.gpio + ASR_AUDIO_SG_GPIO_STATUS, status,
		(status & ~ASR_AUDIO_SG_STATUS_TREADY) == ASR_AUDIO_SG_STATUS_DONE4_NO_READY, 100, TIMEOUT_US)) goto fail;
	pr_info("ASR_P3005_SG %s DONE epoch=1 status=0x%08x t_ns=%llu\n", run_id, status, (unsigned long long)ktime_get_ns());
	if (drain_batch_barrier(1, 2) || held_snapshot("after_e1_b", &leases[0], held)) goto fail;
	stage = "E1_STOP";
	if (stop_epoch(false)) goto fail;
	p.dma_touched = false;
	if (held_snapshot("after_e1_reset", &leases[0], held) || reacquire_channel()) goto fail;
	stage = "E2_ARM";
	if (begin_epoch(2)) goto fail;
	p.batch = 3;
	if (stage_batch(1, 2, false) || core_run_epoch() || go(ASR_AUDIO_SG_CTRL_EPOCH2_GO2)) goto fail;
	stage = "E2_DATA";
	if (wait_batch(&p.cb[1], &p.cb[2]) || acquire_one(1, 0, 2, &leases[4]) ||
	    acquire_one(2, 1, 2, &leases[5])) goto fail;
	if (release_one(&leases[4])) goto fail;
	leases[4].key.serial = 0;
	if (release_one(&leases[5])) goto fail;
	leases[5].key.serial = 0;
	if (readl_poll_timeout(p.gpio + ASR_AUDIO_SG_GPIO_STATUS, status,
		(status & ~ASR_AUDIO_SG_STATUS_TREADY) == ASR_AUDIO_SG_STATUS_DONE2_NO_READY, 100, TIMEOUT_US)) goto fail;
	pr_info("ASR_P3005_SG %s DONE epoch=2 status=0x%08x t_ns=%llu\n", run_id, status, (unsigned long long)ktime_get_ns());
	if (drain_batch_barrier(1, 2) || held_snapshot("after_e2_data", &leases[0], held)) goto fail;
	if (release_one(&leases[0])) goto fail;
	leases[0].key.serial = 0;
	stage = "CLEANUP";
	if (stop_epoch(true)) goto fail;
	p.dma_touched = false;
	if (!check_slot(3, false, 0, 0)) goto fail;
	dump_unused("final");
	spin_lock_irqsave(&p.lock, flags); asr_audio_period_observe(&p.period, &view); spin_unlock_irqrestore(&p.lock, flags);
	if (view.phase != ASR_AUDIO_PERIOD_PHASE_CLOSED || !view.release_allowed || view.lease_refs || view.descriptor_refs) goto fail;
	hrtimer_cancel(&p.timer);
	if (READ_ONCE(p.offline) || READ_ONCE(p.quarantine)) goto fail;
	release_resources();
	pr_info("ASR_P3005_SG %s CLEANUP safe=1 core_closed=1 release_allowed=1 buffers=0 coherent_bytes=0 descriptor_refs=0 lease_refs=0 context_refs=0 executor_refs=0 channel_refs=0 t_ns=%llu\n", run_id, (unsigned long long)ktime_get_ns());
	pr_info("ASR_P3005_SG %s RESULT result=PASS stage=CLEANUP error=0 safe=1 periods=6 bytes=1536 deployable=0 t_ns=%llu\n", run_id, (unsigned long long)ktime_get_ns());
	WRITE_ONCE(safe, true); WRITE_ONCE(result, 0); WRITE_ONCE(completed, true);
	if (p.pinned) { p.pinned = false; module_put(THIS_MODULE); }
	return;
fail:
	if (ret >= 0) ret = -EIO;
	pr_err("ASR_P3005_SG %s FAILURE stage=%s error=%d t_ns=%llu\n", run_id, stage, ret, (unsigned long long)ktime_get_ns());
	spin_lock_irqsave(&p.lock, flags); asr_audio_period_observe(&p.period, &view); spin_unlock_irqrestore(&p.lock, flags);
	if (view.phase == ASR_AUDIO_PERIOD_PHASE_PREPARING || view.phase == ASR_AUDIO_PERIOD_PHASE_RUNNING) {
		spin_lock_irqsave(&p.lock, flags);
		asr_audio_period_invalidate(&p.period, p.epoch, ASR_AUDIO_PERIOD_REASON_PROTOCOL, (u32)-ret, ktime_get_ns());
		asr_audio_period_observe(&p.period, &view);
		spin_unlock_irqrestore(&p.lock, flags);
	}
	if ((p.dma_touched || view.phase == ASR_AUDIO_PERIOD_PHASE_PREPARING ||
	     view.phase == ASR_AUDIO_PERIOD_PHASE_RUNNING || view.phase == ASR_AUDIO_PERIOD_PHASE_RECOVERING) &&
	    !READ_ONCE(p.quarantine) && !READ_ONCE(p.offline)) {
		/* A failed path must still prove stop before touching any DMA-owned data. */
		writel(ASR_AUDIO_SG_CTRL_STOP, p.gpio + ASR_AUDIO_SG_GPIO_CTRL);
		if (!p.rx || !stop_and_prove()) WRITE_ONCE(p.quarantine, true);
		else {
			u32 cr, sr;
			synchronize_irq(p.irq); dmaengine_synchronize(p.rx);
			cr = readl(p.dma_regs + RX_CR); sr = readl(p.dma_regs + RX_SR);
			if ((cr & (CR_RUN | CR_RESET)) || !(sr & SR_HALTED) || !(sr & SR_SG) || (sr & (SR_ERRORS | SR_IRQS)) || !reset_source()) WRITE_ONCE(p.quarantine, true);
			else {
				spin_lock_irqsave(&p.lock, flags);
				if (asr_audio_period_stop_proof(&p.period, p.epoch, ASR_AUDIO_PERIOD_PROOF_ALL, ktime_get_ns()) != ASR_AUDIO_PERIOD_RC_OK)
					WRITE_ONCE(p.quarantine, true);
				asr_audio_period_observe(&p.period, &view);
				if (view.phase == ASR_AUDIO_PERIOD_PHASE_OFFLINE) WRITE_ONCE(p.quarantine, true);
				spin_unlock_irqrestore(&p.lock, flags);
				if (!READ_ONCE(p.quarantine)) p.dma_touched = false;
			}
		}
	}
	if (!READ_ONCE(p.quarantine) && !READ_ONCE(p.offline) && !p.dma_touched) {
		for (u32 i = 0; i < ARRAY_SIZE(leases); i++) if (leases[i].key.serial) {
			if (release_one(&leases[i])) { WRITE_ONCE(p.quarantine, true); break; }
		}
	}
	if (!READ_ONCE(p.quarantine) && !READ_ONCE(p.offline) && !p.dma_touched) {
		spin_lock_irqsave(&p.lock, flags);
		asr_audio_period_close(&p.period, ktime_get_ns());
		asr_audio_period_observe(&p.period, &view);
		spin_unlock_irqrestore(&p.lock, flags);
		if (view.phase != ASR_AUDIO_PERIOD_PHASE_CLOSED || !view.release_allowed || view.lease_refs || view.descriptor_refs)
			WRITE_ONCE(p.quarantine, true);
	}
	if (!READ_ONCE(p.quarantine) && !READ_ONCE(p.offline) && !p.dma_touched) {
		hrtimer_cancel(&p.timer);
		if (READ_ONCE(p.offline) || READ_ONCE(p.quarantine)) WRITE_ONCE(quarantine, true);
		else {
			release_resources(); WRITE_ONCE(safe, true);
			if (p.pinned) { p.pinned = false; module_put(THIS_MODULE); }
		}
	} else WRITE_ONCE(quarantine, true);
	WRITE_ONCE(result, ret); WRITE_ONCE(completed, true);
	pr_err("ASR_P3005_SG %s RESULT result=%s stage=%s error=%d safe=%u periods=0 bytes=0 deployable=0 t_ns=%llu\n",
		run_id, READ_ONCE(p.offline) ? "OFFLINE" : "FAIL", stage, ret, safe, (unsigned long long)ktime_get_ns());
}

static int audio_probe(struct platform_device *pdev)
{
	struct device_node *node = NULL;
	struct of_phandle_args provider;
	struct device *dma_dev;
	struct asr_audio_period_cfg cfg = {
		.slot_count = ASR_AUDIO_SG_SLOT_COUNT, .period_samples = ASR_AUDIO_SG_PERIOD_SAMPLES,
		.sample_rate_hz = ASR_AUDIO_SG_SAMPLE_RATE_HZ, .valid_bits = ASR_AUDIO_SG_VALID_BITS,
		.min_ready = ASR_AUDIO_SG_MIN_READY, .recovery_budget_ns = 1000000000ULL,
	};
	struct asr_audio_period_slot_config configs[ASR_AUDIO_SG_SLOT_COUNT];
	u32 i, cr, sr, status;
	int ret;

	spin_lock_init(&p.lock);
	ret = validate_dt(&node, &p.irq);
	if (ret) goto fail;
	if (node != pdev->dev.of_node) { ret = -ENODEV; goto fail_node; }
	p.consumer = pdev; get_device(&pdev->dev);
	p.rx = dma_request_chan(&pdev->dev, "s2mm");
	if (IS_ERR(p.rx)) { ret = PTR_ERR(p.rx); p.rx = NULL; goto fail_node; }
	dma_dev = dmaengine_get_dma_device(p.rx);
	if (!dma_dev || !dma_dev->of_node || !dma_dev->driver || strcmp(dma_dev->driver->name, "xilinx-vdma") ||
	    !of_device_is_compatible(dma_dev->of_node, "xlnx,axi-dma-1.00.a")) { ret = -ENODEV; goto fail_node; }
	if (of_parse_phandle_with_args(node, "dmas", "#dma-cells", 0, &provider)) { ret = -ENODEV; goto fail_node; }
	ret = provider.np == dma_dev->of_node ? 0 : -ENODEV; of_node_put(provider.np);
	if (ret) goto fail_node;
	p.dma_dev = get_device(dma_dev);
	p.gpio_region = request_mem_region(ASR_AUDIO_SG_GPIO_BASE, ASR_AUDIO_SG_WINDOW_BYTES, "asr-audio-sg-probe");
	if (!p.gpio_region) { ret = -EBUSY; goto fail_node; }
	p.gpio = ioremap(ASR_AUDIO_SG_GPIO_BASE, ASR_AUDIO_SG_WINDOW_BYTES);
	p.dma_regs = ioremap(ASR_AUDIO_SG_DMA_BASE, ASR_AUDIO_SG_WINDOW_BYTES);
	if (!p.gpio || !p.dma_regs) { ret = -ENOMEM; goto fail_node; }
	status = readl(p.gpio + ASR_AUDIO_SG_GPIO_STATUS);
	cr = readl(p.dma_regs + RX_CR); sr = readl(p.dma_regs + RX_SR);
	if ((status & ASR_AUDIO_SG_FIXTURE_MASK) != ASR_AUDIO_SG_FIXTURE_ID ||
	    (status & (ASR_AUDIO_SG_STATUS_RESET | ASR_AUDIO_SG_STATUS_BUSY | ASR_AUDIO_SG_STATUS_FAULT | ASR_AUDIO_SG_STATUS_TVALID)) ||
	    !(status & ASR_AUDIO_SG_STATUS_QUIESCENT) || (cr & (CR_RUN | CR_RESET)) ||
	    (cr & (BIT(12) | BIT(14))) != (BIT(12) | BIT(14)) ||
	    !(sr & SR_HALTED) || !(sr & SR_SG) || (sr & (SR_ERRORS | SR_IRQS))) { ret = -EIO; goto fail_node; }
	memset(configs, 0, sizeof(configs));
	for (i = 0; i < ASR_AUDIO_SG_SLOT_COUNT; i++) {
		p.buffer[i] = dma_alloc_coherent(p.dma_dev, ASR_AUDIO_SG_ALLOCATION_BYTES, &p.dma[i], GFP_KERNEL);
		if (!p.buffer[i]) { ret = -ENOMEM; goto fail_node; }
		if (p.dma[i] > 0x40000000ULL - ASR_AUDIO_SG_ALLOCATION_BYTES ||
		    !IS_ALIGNED(p.dma[i] + ASR_AUDIO_SG_GUARD_BYTES, 8)) { ret = -ERANGE; goto fail_node; }
		memset(p.buffer[i], 0xa0 + i, ASR_AUDIO_SG_ALLOCATION_BYTES);
		if (i != 3) memset(p.buffer[i] + ASR_AUDIO_SG_GUARD_BYTES, 0xc0 + i, ASR_AUDIO_SG_PERIOD_BYTES);
		configs[i].buffer_handle = i + 1; configs[i].allocation_generation = 1;
		configs[i].capacity_bytes = ASR_AUDIO_SG_PERIOD_BYTES;
	}
	if (asr_audio_period_init(&p.period, &cfg, p.slots, configs, ktime_get_ns()) != ASR_AUDIO_PERIOD_RC_OK) { ret = -EINVAL; goto fail_node; }
	pr_info("ASR_P3005_SG %s CONFIG profile_sha256=%s provider_sha256=62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b kernel=%s provider=%s provider_of=%pOF dma_base=0x%08x gpio_base=0x%08x linux_irq=%d dt_spi=%u p=%u n=%u valid_bits=%u metadata_hz=%u allocation_bytes=%u build_id=0x%08x firmware_name=%s t_ns=%llu\n",
		run_id, ASR_AUDIO_SG_PROFILE_SHA256, utsname()->release, dma_dev->driver->name, dma_dev->of_node,
		ASR_AUDIO_SG_DMA_BASE, ASR_AUDIO_SG_GPIO_BASE, p.irq, ASR_AUDIO_SG_AUDIO_SPI,
		ASR_AUDIO_SG_PERIOD_SAMPLES, ASR_AUDIO_SG_SLOT_COUNT, ASR_AUDIO_SG_VALID_BITS, ASR_AUDIO_SG_SAMPLE_RATE_HZ,
		ASR_AUDIO_SG_SLOT_COUNT * ASR_AUDIO_SG_ALLOCATION_BYTES, ASR_AUDIO_SG_BUILD_ID,
		ASR_AUDIO_SG_FIRMWARE_NAME, (unsigned long long)ktime_get_ns());
	hrtimer_init(&p.timer, CLOCK_MONOTONIC, HRTIMER_MODE_REL); p.timer.function = supervisor_tick;
	__module_get(THIS_MODULE); p.pinned = true;
	hrtimer_start(&p.timer, ms_to_ktime(10), HRTIMER_MODE_REL);
	schedule_work(&probe_work);
	of_node_put(node);
	return 0;
fail_node:
	of_node_put(node);
fail:
	release_resources();
	WRITE_ONCE(result, ret); WRITE_ONCE(completed, true); WRITE_ONCE(safe, true);
	return ret;
}

static void audio_remove(struct platform_device *pdev)
{
	if (READ_ONCE(p.quarantine) || !READ_ONCE(completed) || !READ_ONCE(safe)) {
		WRITE_ONCE(p.quarantine, true); WRITE_ONCE(quarantine, true);
		if (!p.pinned) { __module_get(THIS_MODULE); p.pinned = true; }
		return;
	}
	release_resources();
}

static const struct of_device_id audio_matches[] = {
	{ .compatible = "asr,navigator-audio-sg-test-v1" }, { }
};
MODULE_DEVICE_TABLE(of, audio_matches);
static struct platform_driver audio_driver = {
	.probe = audio_probe, .remove = audio_remove,
	.driver = { .name = "asr-audio-sg-probe", .of_match_table = audio_matches, .suppress_bind_attrs = true },
};
static int __init audio_init(void)
{
	if (!enable || !allow_synthetic || !valid_id(run_id)) return -EINVAL;
	if (strcmp(utsname()->release, "6.12.40-xilinx-g31626ef92ff1")) return -ENODEV;
	return platform_driver_register(&audio_driver);
}
static void __exit audio_exit(void)
{
	cancel_work_sync(&probe_work);
	platform_driver_unregister(&audio_driver);
}
module_init(audio_init);
module_exit(audio_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("P3-005 synthetic independent Audio SG DMA probe");
