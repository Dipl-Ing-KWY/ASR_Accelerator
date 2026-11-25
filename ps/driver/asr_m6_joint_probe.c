// SPDX-License-Identifier: GPL-2.0
/* P3-004 test-only DMAEngine transport probe; no production UAPI. */
#include <linux/completion.h>
#include <linux/interrupt.h>
#include <linux/ioport.h>
#include <linux/of_irq.h>
#include <linux/ktime.h>
#include <linux/spinlock.h>
#include "asr_m6_control_generated.h"
#include "asr_m6_joint_board_generated.h"
#ifdef ASR_PROJECTION_REPLAY
#include "asr_projection_replay_vectors_generated.h"
#include <linux/build_bug.h>
#include <linux/firmware.h>
#include <linux/slab.h>
#define ASR_P4_REPLAY_SHA256_SOURCE_SHA256 "09ad1c8a9821eb3f620867c350765943e5b3f97d34f5e1c073dea7e9e2e0ad9c"
void asr_p4_replay_sha256(const u8 *data, unsigned int len, u8 *out);
static_assert(ASR_M6_WORK_OUT_0_BLOCK_ID == 1u, "P4 OUT block identity changed");
static_assert(ASR_M6_WORK_OUT_0_SHAPE_ID == 1u, "P4 OUT shape identity changed");
static_assert(ASR_M6_WORK_OUT_0_WORK_ID == 0u, "P4 OUT work identity changed");
static_assert(ASR_M6_WORK_OUT_0_EXPECT_IN_BYTES == 38920u, "P4 OUT input length changed");
static_assert(ASR_M6_WORK_OUT_0_EXPECT_OUT_BYTES == 256u, "P4 OUT result length changed");
static_assert(ASR_M6_WORK_FFN3_0_BLOCK_ID == 2u, "P4 FFN3 block identity changed");
static_assert(ASR_M6_WORK_FFN3_0_SHAPE_ID == 1u, "P4 FFN3 shape identity changed");
static_assert(ASR_M6_WORK_FFN3_0_WORK_ID == 0u, "P4 FFN3 work identity changed");
static_assert(ASR_M6_WORK_FFN3_0_EXPECT_IN_BYTES == 10248u, "P4 FFN3 input length changed");
static_assert(ASR_M6_WORK_FFN3_0_EXPECT_OUT_BYTES == 256u, "P4 FFN3 result length changed");
static_assert(ASR_P4_OUT_TX_BYTES == 38920u && ASR_P4_OUT_GOLD_BYTES == 256u, "P4 OUT vector lengths changed");
static_assert(ASR_P4_FFN3_TX_BYTES == 10248u && ASR_P4_FFN3_GOLD_BYTES == 256u, "P4 FFN3 vector lengths changed");
static_assert(ASR_P4_OUT_TX_OFFSET == 0u, "P4 OUT TX offset changed");
static_assert(ASR_P4_OUT_TX_OFFSET + ASR_P4_OUT_TX_BYTES == ASR_P4_OUT_GOLD_OFFSET, "P4 OUT TX/GOLD layout mismatch");
static_assert(ASR_P4_OUT_GOLD_OFFSET + ASR_P4_OUT_GOLD_BYTES == ASR_P4_FFN3_TX_OFFSET, "P4 OUT/FFN3 layout mismatch");
static_assert(ASR_P4_FFN3_TX_OFFSET + ASR_P4_FFN3_TX_BYTES == ASR_P4_FFN3_GOLD_OFFSET, "P4 FFN3 TX/GOLD layout mismatch");
static_assert(ASR_P4_FFN3_GOLD_OFFSET + ASR_P4_FFN3_GOLD_BYTES == ASR_P4_REPLAY_FW_BYTES, "P4 firmware size mismatch");
#endif
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/dmaengine.h>
#include <linux/dma-mapping.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/string.h>
#include <linux/utsname.h>

#define BASE ASR_M6_JOINT_DMA_BASE
#define SIZE ASR_M6_JOINT_WINDOW_BYTES
#define TX_CR 0x00
#define TX_SR 0x04
#define RX_CR 0x30
#define RX_SR 0x34
#define RX_ADDR 0x48
#define RX_LEN 0x58
#define CR_RUN BIT(0)
#define CR_RESET BIT(2)
#define SR_HALTED BIT(0)
#define SR_IDLE BIT(1)
#define SR_SG BIT(3)
#define SR_ERRORS 0x770
#define GUARD 8
#define MAX_LEN 4096
#define BUF_SIZE (GUARD + MAX_LEN + 32 + 32)
#define TIMEOUT_MS 2000
#define MISSING_MS 50

#ifdef ASR_PROJECTION_REPLAY
#define TRACE_PREFIX "ASR_P4_005_REPLAY_TRACE"
#define RESULT_PREFIX "ASR_P4_005_REPLAY"
#define CONSUMER_COMPAT "asr,navigator-projection-replay-v1"
#define TRACE_FIXTURE ASR_M6_JOINT_FIXTURE_ID
#undef MAX_LEN
#define MAX_LEN 38920
#undef BUF_SIZE
#define BUF_SIZE (GUARD + MAX_LEN + 32 + 32)
#else
#define TRACE_PREFIX "ASR_P3004_M6_TRACE"
#define RESULT_PREFIX "ASR_P3004_M6"
#define CONSUMER_COMPAT "asr,navigator-m6-joint-v1"
#define TRACE_FIXTURE ASR_M6_JOINT_FIXTURE_ID
#endif

static bool enable;
module_param(enable, bool, 0400);
static char *run_id;
module_param(run_id, charp, 0400);
static int result = -EINPROGRESS;
module_param(result, int, 0444);

struct callback_state {
	struct completion done;
	enum dmaengine_tx_result result;
	dma_cookie_t cookie;
	u32 tag, epoch;
	const char *name;
	bool result_valid, seen;
};
struct probe_state {
	struct platform_device *consumer;
	struct dma_chan *tx, *rx;
	struct device *dma_dev;
	void __iomem *regs, *m6, *gpio;
	struct resource *m6_region, *gpio_region;
	int irq;
	bool irq_requested, irq_disabled;
	struct completion irq_done, activity;
	u32 irq_status, irq_tag, irq_state, irq_error, irq_in, irq_out;
	u32 current_tag, epoch, seq;
	bool unexpected_irq;
	spinlock_t event_lock;
	u8 *txbuf, *rxbuf;
	dma_addr_t txdma, rxdma;
	struct callback_state txcb, rxcb;
	bool quarantine, pinned;
#ifdef ASR_PROJECTION_REPLAY
	const struct firmware *vectors;
#endif
};
static struct probe_state p;

static void done_cb(void *arg, const struct dmaengine_result *res)
{
	struct callback_state *cb = arg;
	unsigned long flags;
	u32 seq;
	bool duplicate;
	u64 when = ktime_get_ns();

	spin_lock_irqsave(&p.event_lock, flags);
	duplicate = cb->seen;
	if (!duplicate) {
		cb->seen = true;
		cb->result = res ? res->result : DMA_TRANS_ABORTED;
		cb->result_valid = !!res;
	}
	seq = ++p.seq;
	spin_unlock_irqrestore(&p.event_lock, flags);
	pr_info(TRACE_PREFIX " %s EVENT kind=%s epoch=%u tag=%u seq=%u ns=%llu cookie=%d valid=%d result=%d duplicate=%d\n",
		run_id, cb->name, cb->epoch, cb->tag, seq, (unsigned long long)when, cb->cookie, cb->result_valid, cb->result, duplicate);
	if (!duplicate) { complete(&cb->done); complete(&p.activity); }
}

static bool valid_id(const char *s)
{
	size_t i, n;

	if (!s)
		return false;
	n = strlen(s);
	if (n < 8 || n > 32)
		return false;
	for (i = 0; i < n; i++)
		if (!((s[i] >= 'a' && s[i] <= 'z') ||
		      (s[i] >= 'A' && s[i] <= 'Z') ||
		      (s[i] >= '0' && s[i] <= '9') || s[i] == '_'))
			return false;
	return true;
}

#ifdef ASR_PROJECTION_REPLAY
struct work_case;
static int verify_vectors_firmware(const struct firmware *fw)
{
	u8 digest[32], expected[32];

	if (!fw || fw->size != ASR_P4_REPLAY_FW_BYTES ||
	    hex2bin(expected, ASR_P4_REPLAY_FW_SHA256, sizeof(expected)))
		return -EINVAL;
	asr_p4_replay_sha256(fw->data, fw->size, digest);
	return memcmp(digest, expected, sizeof(digest)) ? -EBADMSG : 0;
}

static const u8 *projection_tx(const struct work_case *w);
static const u8 *projection_golden(const struct work_case *w);
#endif

static int validate_dt(struct device_node **consumer)
{
	struct device_node *root, *n, *other, *ch;
	struct resource r;
	struct of_phandle_args a, b;
	u32 val;
	int rc = -EINVAL, channels = 0, tx_channels = 0, rx_channels = 0;

	root = of_find_node_by_path("/");
	if (!root || of_property_count_strings(root, "compatible") != 1 ||
	    !of_device_is_compatible(root, "xlnx,zynq-7000")) {
		pr_err(TRACE_PREFIX " %s DT_FAIL root=%pOF compatible_count=%d zynq=%d\n", run_id,
		       root, root ? of_property_count_strings(root, "compatible") : -1,
		       root ? of_device_is_compatible(root, "xlnx,zynq-7000") : 0);
		goto out_root;
	}
	n = of_find_compatible_node(NULL, NULL, CONSUMER_COMPAT);
	if (!n) {
		pr_err(TRACE_PREFIX " %s DT_FAIL missing_consumer\n", run_id);
		goto out_root;
	}
	other = of_find_compatible_node(of_node_get(n), NULL, CONSUMER_COMPAT);
	if (other) {
		pr_err(TRACE_PREFIX " %s DT_FAIL duplicate_consumer=%pOF\n", run_id, other);
		of_node_put(other);
		goto out_n;
	}
	if (of_parse_phandle_with_args(n, "dmas", "#dma-cells", 0, &a)) {
		pr_err(TRACE_PREFIX " %s DT_FAIL tx_phandle\n", run_id);
		goto out_n;
	}
	if (of_parse_phandle_with_args(n, "dmas", "#dma-cells", 1, &b)) {
		pr_err(TRACE_PREFIX " %s DT_FAIL rx_phandle\n", run_id);
		goto out_a;
	}
	{
		struct resource trace_r = { };
		u32 aw = 0, lw = 0;
		int ar = of_address_to_resource(a.np, 0, &trace_r);
		int av = of_property_read_u32(a.np, "xlnx,addrwidth", &aw);
		int lv = of_property_read_u32(a.np, "xlnx,sg-length-width", &lw);

		pr_info(TRACE_PREFIX " %s DT consumer=%pOF tx=%pOF/%d/%u rx=%pOF/%d/%u names=%d,%d compatible=%d resource_ret=%d start=%pa end=%pa addrwidth=%d/%u lengthwidth=%d/%u sg=%d\n",
			run_id, n, a.np, a.args_count, a.args[0], b.np, b.args_count, b.args[0],
			of_property_match_string(n, "dma-names", "mm2s"),
			of_property_match_string(n, "dma-names", "s2mm"),
			of_device_is_compatible(a.np, "xlnx,axi-dma-1.00.a"), ar,
			&trace_r.start, &trace_r.end, av, aw, lv, lw,
			of_property_read_bool(a.np, "xlnx,include-sg"));
	}
	if (a.np != b.np || a.args_count != 1 || b.args_count != 1 ||
	    a.args[0] != 0 || b.args[0] != 1 ||
	    of_property_match_string(n, "dma-names", "mm2s") != 0 ||
	    of_property_match_string(n, "dma-names", "s2mm") != 1 ||
	    !of_device_is_compatible(a.np, "xlnx,axi-dma-1.00.a") ||
	    of_address_to_resource(a.np, 0, &r) || r.start != BASE ||
	    resource_size(&r) != SIZE ||
	    of_property_read_u32(a.np, "xlnx,addrwidth", &val) || val != 32 ||
	    of_property_read_u32(a.np, "xlnx,sg-length-width", &val) || val != 16 ||
	    of_property_read_bool(a.np, "xlnx,include-sg"))
	{
		pr_err(TRACE_PREFIX " %s DT_FAIL provider_properties\n", run_id);
		goto out_b;
	}
	for_each_available_child_of_node(a.np, ch) {
		u32 width = 0;
		int wr = of_property_read_u32(ch, "xlnx,datawidth", &width);

		pr_info(TRACE_PREFIX " %s DT child=%pOF tx=%d rx=%d width=%d/%u dre=%d\n",
			run_id, ch, of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel"),
			of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel"), wr, width,
			of_property_read_bool(ch, "xlnx,include-dre"));
		if ((!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel") &&
		     !of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel")) ||
		    of_property_read_u32(ch, "xlnx,datawidth", &val) || val != 64 ||
		    of_property_read_bool(ch, "xlnx,include-dre")) {
			pr_err(TRACE_PREFIX " %s DT_FAIL child_properties\n", run_id);
			of_node_put(ch);
			goto out_b;
		}
		tx_channels += !!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel");
		rx_channels += !!of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel");
		channels++;
	}
	if (channels != 2 || tx_channels != 1 || rx_channels != 1) {
		pr_err(TRACE_PREFIX " %s DT_FAIL channel_counts=%d/%d/%d\n", run_id, channels, tx_channels, rx_channels);
		goto out_b;
	}
	*consumer = of_node_get(n);
	rc = 0;
out_b:
	of_node_put(b.np);
out_a:
	of_node_put(a.np);
out_n:
	of_node_put(n);
out_root:
	of_node_put(root);
	return rc;
}

static bool ready_to_start(void)
{
	u32 tc = readl(p.regs + TX_CR), ts = readl(p.regs + TX_SR);
	u32 rc = readl(p.regs + RX_CR), rs = readl(p.regs + RX_SR);
	u32 irqs = BIT(12) | BIT(14);

	pr_info(TRACE_PREFIX " %s READY tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x\n",
		run_id, tc, ts, rc, rs);
	return !(tc & (CR_RUN | CR_RESET)) && !(rc & (CR_RUN | CR_RESET)) &&
		(ts & SR_HALTED) && (rs & SR_HALTED) &&
		!(ts & (SR_SG | SR_ERRORS)) && !(rs & (SR_SG | SR_ERRORS)) &&
		(tc & irqs) == irqs && (rc & irqs) == irqs;
}

/* Provider's terminate reports success even when reset fails. Read back both. */
static bool stop_and_prove(void)
{
	u32 v, tc, ts, rc, rs;
	int t, r, poll;

	t = dmaengine_terminate_sync(p.tx);
	r = dmaengine_terminate_sync(p.rx);
	poll = readl_poll_timeout(p.regs + RX_CR, v,
		!(v & (CR_RUN | CR_RESET)) &&
		!(readl(p.regs + TX_CR) & (CR_RUN | CR_RESET)) &&
		(readl(p.regs + RX_SR) & SR_HALTED) &&
		(readl(p.regs + TX_SR) & SR_HALTED), 100, 1000000);
	tc = readl(p.regs + TX_CR); ts = readl(p.regs + TX_SR);
	rc = readl(p.regs + RX_CR); rs = readl(p.regs + RX_SR);
	pr_info(TRACE_PREFIX " %s STOP tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x terminate_tx=%d terminate_rx=%d\n",
		run_id, tc, ts, rc, rs, t, r);
	return !t && !r && !poll &&
		!(tc & (CR_RUN | CR_RESET)) && !(rc & (CR_RUN | CR_RESET)) &&
		(ts & SR_HALTED) && (rs & SR_HALTED);
}

#ifndef ASR_PROJECTION_REPLAY
static u8 pattern(size_t i, u32 tag)
{
	return (u8)((i * 37 + 19) ^ (i >> 3) ^ tag);
}
#endif

static int submit(struct dma_chan *chan, dma_addr_t addr, size_t len,
		  enum dma_transfer_direction dir, struct callback_state *cb)
{
	struct dma_async_tx_descriptor *desc;
	dma_cookie_t cookie;

	init_completion(&cb->done);
	cb->result = DMA_TRANS_ABORTED;
	cb->result_valid = false;
	cb->seen = false;
	desc = dmaengine_prep_slave_single(chan, addr, len, dir,
					 DMA_PREP_INTERRUPT | DMA_CTRL_ACK);
	if (!desc)
		return -EIO;
	desc->callback_result = done_cb;
	desc->callback_param = cb;
	cookie = dmaengine_submit(desc);
	if (dma_submit_error(cookie))
		return cookie;
	cb->cookie = cookie;
	dma_wmb();
	dma_async_issue_pending(chan);
	return 0;
}

static irqreturn_t joint_irq(int irq, void *data)
{
	struct probe_state *st = data;
	u32 event = readl(st->m6 + ASR_M6_REG_IRQ_STATUS);
	u32 tag, state, error, in_count, out_count, seq, epoch;
	bool duplicate = false, unexpected = false;
	unsigned long flags;
	u64 when = ktime_get_ns();

	if (!event)
		return IRQ_NONE;
	tag = readl(st->m6 + ASR_M6_REG_ACTIVE_TAG);
	state = readl(st->m6 + ASR_M6_REG_STATUS);
	error = readl(st->m6 + ASR_M6_REG_ERROR_CODE);
	in_count = readl(st->m6 + ASR_M6_REG_IN_BYTES_ACCEPTED);
	out_count = readl(st->m6 + ASR_M6_REG_OUT_BYTES_ACCEPTED);
	/* Mask first; busy ERROR is not legal to acknowledge with W1C. */
	writel(0, st->m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(st->m6 + ASR_M6_REG_IRQ_ENABLE);
	spin_lock_irqsave(&st->event_lock, flags);
	epoch = st->epoch;
	if (tag == st->current_tag && !completion_done(&st->irq_done)) {
		seq = ++st->seq;
		st->irq_status = event; st->irq_tag = tag; st->irq_state = state;
		st->irq_error = error; st->irq_in = in_count; st->irq_out = out_count;
		complete(&st->irq_done);
		complete(&st->activity);
	} else if (tag == st->current_tag && tag == st->irq_tag &&
		   event == st->irq_status && state == st->irq_state && error == st->irq_error &&
		   in_count == st->irq_in && out_count == st->irq_out) {
		duplicate = true;
		seq = 0;
	} else {
		unexpected = true;
		seq = 0;
		st->unexpected_irq = true;
		complete(&st->activity);
	}
	spin_unlock_irqrestore(&st->event_lock, flags);
	if (duplicate || unexpected)
		pr_info(TRACE_PREFIX " %s %s epoch=%u tag=%u ns=%llu irq=%08x status=%08x error=%08x in=%u out=%u\n",
			run_id, duplicate ? "IRQ_DUP" : "IRQ_BAD", epoch, tag, (unsigned long long)when,
			event, state, error, in_count, out_count);
	else
		pr_info(TRACE_PREFIX " %s EVENT kind=PL epoch=%u tag=%u seq=%u ns=%llu irq=%08x status=%08x error=%08x in=%u out=%u\n",
			run_id, epoch, tag, seq, (unsigned long long)when, event, state, error, in_count, out_count);
	return IRQ_HANDLED;
}

static bool m6_reset_state(void)
{
	static const u32 offsets[] = {
		ASR_M6_REG_STATUS, ASR_M6_REG_IRQ_STATUS, ASR_M6_REG_IRQ_ENABLE,
		ASR_M6_REG_BLOCK_ID, ASR_M6_REG_SHAPE_ID, ASR_M6_REG_WORK_ID,
		ASR_M6_REG_HOST_TAG, ASR_M6_REG_EXPECT_IN_BYTES, ASR_M6_REG_EXPECT_OUT_BYTES,
		ASR_M6_REG_ACTIVE_TAG, ASR_M6_REG_IN_BYTES_ACCEPTED, ASR_M6_REG_OUT_BYTES_ACCEPTED,
		ASR_M6_REG_ERROR_CODE, ASR_M6_REG_ELAPSED_CYCLES_HI, ASR_M6_REG_ELAPSED_CYCLES_LO,
		ASR_M6_REG_ELAPSED_CYCLES_HI,
	};
	u32 values[ARRAY_SIZE(offsets)], ip, abi, build, config;
	size_t i;
	bool valid;

	ip = readl(p.m6 + ASR_M6_REG_IP_ID); abi = readl(p.m6 + ASR_M6_REG_ABI_VERSION);
	build = readl(p.m6 + ASR_M6_REG_BUILD_ID); config = readl(p.m6 + ASR_M6_REG_CONFIG_ID);
	valid = ip == ASR_M6_IP_ID && abi == ASR_M6_ABI_VERSION && build == ASR_M6_BUILD_ID && config == ASR_M6_CONFIG_ID;
	for (i = 0; i < ARRAY_SIZE(offsets); i++) {
		values[i] = readl(p.m6 + offsets[i]);
		if (values[i]) valid = false;
	}
	pr_info(TRACE_PREFIX " %s RESET_STATE ip=%08x abi=%08x build=%08x config=%08x status=%08x irq=%08x enable=%08x block=%08x shape=%08x work=%08x host=%08x expect_in=%08x expect_out=%08x active=%08x in=%08x out=%08x error=%08x hi_before=%08x lo=%08x hi_after=%08x\n",
		run_id, ip, abi, build, config, values[0], values[1], values[2], values[3], values[4], values[5], values[6], values[7], values[8], values[9], values[10], values[11], values[12], values[13], values[14], values[15]);
	return valid;
}

/* Only call after DMA stop was proved; never access M6 during assertion. */
static bool reset_local(void)
{
	u32 before, asserted, released;
	bool valid;

	/* Disable and drain the GIC line itself before reset can block AXI-Lite. */
	disable_irq(p.irq);
	p.irq_disabled = true;
	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	before = readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS);
	if (before != ASR_M6_JOINT_FIXTURE_ID) {
		p.quarantine = true;
		return false;
	}
	writel(ASR_M6_JOINT_RESET_BIT, p.gpio + ASR_M6_JOINT_GPIO_RESET);
	asserted = readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS);
	udelay(10);
	writel(0, p.gpio + ASR_M6_JOINT_GPIO_RESET);
	released = readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS);
	udelay(10);
	pr_info(TRACE_PREFIX " %s RESET before=%08x asserted=%08x released=%08x\n",
		run_id, before, asserted, released);
	valid = asserted == (ASR_M6_JOINT_FIXTURE_ID | ASR_M6_JOINT_RESET_BIT) &&
		released == ASR_M6_JOINT_FIXTURE_ID && m6_reset_state();
	if (!valid) {
		p.quarantine = true;
		return false;
	}
	enable_irq(p.irq);
	p.irq_disabled = false;
	return true;
}

struct work_case {
	u32 block, shape, work, in_len, out_len, tag;
};

#ifdef ASR_PROJECTION_REPLAY
static const u8 *projection_tx(const struct work_case *w)
{
	if (w->block == ASR_M6_WORK_OUT_0_BLOCK_ID)
		return p.vectors->data + ASR_P4_OUT_TX_OFFSET;
	if (w->block == ASR_M6_WORK_FFN3_0_BLOCK_ID)
		return p.vectors->data + ASR_P4_FFN3_TX_OFFSET;
	return NULL;
}

static const u8 *projection_golden(const struct work_case *w)
{
	if (w->block == ASR_M6_WORK_OUT_0_BLOCK_ID)
		return p.vectors->data + ASR_P4_OUT_GOLD_OFFSET;
	if (w->block == ASR_M6_WORK_FFN3_0_BLOCK_ID)
		return p.vectors->data + ASR_P4_FFN3_GOLD_OFFSET;
	return NULL;
}

#endif

static int m6_config(const struct work_case *w)
{
	unsigned long flags;

	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	synchronize_irq(p.irq);
	if (readl(p.m6 + ASR_M6_REG_STATUS) || readl(p.m6 + ASR_M6_REG_IRQ_STATUS))
		return -EBUSY;
	spin_lock_irqsave(&p.event_lock, flags);
	reinit_completion(&p.irq_done);
	reinit_completion(&p.activity);
	p.irq_status = 0; p.irq_tag = 0; p.irq_state = 0;
	p.irq_error = 0; p.irq_in = 0; p.irq_out = 0;
	p.unexpected_irq = false;
	p.current_tag = w->tag;
	spin_unlock_irqrestore(&p.event_lock, flags);
	writel(w->block, p.m6 + ASR_M6_REG_BLOCK_ID);
	writel(w->shape, p.m6 + ASR_M6_REG_SHAPE_ID);
	writel(w->work, p.m6 + ASR_M6_REG_WORK_ID);
	writel(w->tag, p.m6 + ASR_M6_REG_HOST_TAG);
	writel(w->in_len, p.m6 + ASR_M6_REG_EXPECT_IN_BYTES);
	writel(w->out_len, p.m6 + ASR_M6_REG_EXPECT_OUT_BYTES);
	if (readl(p.m6 + ASR_M6_REG_BLOCK_ID) != w->block ||
	    readl(p.m6 + ASR_M6_REG_SHAPE_ID) != w->shape ||
	    readl(p.m6 + ASR_M6_REG_WORK_ID) != w->work ||
	    readl(p.m6 + ASR_M6_REG_HOST_TAG) != w->tag ||
	    readl(p.m6 + ASR_M6_REG_EXPECT_IN_BYTES) != w->in_len ||
	    readl(p.m6 + ASR_M6_REG_EXPECT_OUT_BYTES) != w->out_len)
		return -EIO;
	writel(ASR_M6_MASK_IRQ_STATUS, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	if (readl(p.m6 + ASR_M6_REG_IRQ_ENABLE) != ASR_M6_MASK_IRQ_STATUS)
		return -EIO;
	pr_info(TRACE_PREFIX " %s CONFIG epoch=%u tag=%u block=%08x shape=%08x work=%08x in=%u out=%u irq_enable=7 ns=%llu\n",
		run_id, p.epoch, w->tag, w->block, w->shape, w->work, w->in_len, w->out_len, (unsigned long long)ktime_get_ns());
	return 0;
}

static int m6_start(const struct work_case *w)
{
	u32 status, tag;

	writel(ASR_M6_CMD_START, p.m6 + ASR_M6_REG_COMMAND);
	tag = readl(p.m6 + ASR_M6_REG_ACTIVE_TAG);
	status = readl(p.m6 + ASR_M6_REG_STATUS);
	pr_info(TRACE_PREFIX " %s START epoch=%u tag=%u active=%08x status=%08x ns=%llu\n", run_id, p.epoch, w->tag, tag, status, (unsigned long long)ktime_get_ns());
	if (tag != w->tag || !(status & (ASR_M6_STATUS_BUSY | ASR_M6_STATUS_DONE |
					 ASR_M6_STATUS_ERROR | ASR_M6_STATUS_ABORTED)) ||
	    (status & (ASR_M6_STATUS_DONE | ASR_M6_STATUS_ERROR | ASR_M6_STATUS_ABORTED)))
		return -EIO;
	return 0;
}

static bool wait_until(struct completion *done, unsigned long deadline)
{
	unsigned long now = jiffies;

	if (time_after_eq(now, deadline)) return false;
	return wait_for_completion_timeout(done, deadline - now) != 0;
}

static int run_work(const struct work_case *w, bool missing, bool retry)
{
	size_t i, cap = ALIGN(w->out_len + 32, 8);
	u32 cr, sr, addr, btt, actual = 0, state, ev, in_count, out_count;
	bool armed = false, tx = false, rx = false, irq = false, guards = true;
#ifdef ASR_PROJECTION_REPLAY
	bool golden = false;
#endif
	unsigned long deadline = jiffies + msecs_to_jiffies(missing ? MISSING_MS : TIMEOUT_MS);
	unsigned long prep_deadline = jiffies + msecs_to_jiffies(100);
	int ret;

	pr_info(TRACE_PREFIX " %s CASE epoch=%u tag=%u in=%u out=%u begin_ns=%llu budget_ms=%u\n",
		run_id, p.epoch, w->tag, w->in_len, w->out_len, (unsigned long long)ktime_get_ns(), missing ? MISSING_MS : TIMEOUT_MS);
	memset(p.txbuf, 0xa5, BUF_SIZE);
	memset(p.rxbuf, 0xa5, BUF_SIZE);
#ifdef ASR_PROJECTION_REPLAY
	if (!projection_tx(w) || !projection_golden(w) ||
	    w->in_len > MAX_LEN || w->out_len != 256) {
		ret = -EINVAL;
		goto stop;
	}
	memcpy(p.txbuf + GUARD, projection_tx(w), w->in_len);
#else
	for (i = 0; i < w->in_len; i++) p.txbuf[GUARD + i] = pattern(i, w->tag);
#endif
	p.txcb.name = "TX"; p.txcb.tag = w->tag; p.txcb.epoch = p.epoch;
	p.rxcb.name = "RX"; p.rxcb.tag = w->tag; p.rxcb.epoch = p.epoch;
	ret = m6_config(w);
	if (ret) goto stop;
	if (time_after_eq(jiffies, deadline)) { ret = -ETIMEDOUT; goto stop; }
	ret = submit(p.rx, p.rxdma + GUARD, cap, DMA_DEV_TO_MEM, &p.rxcb);
	if (ret) goto stop;
	cr = readl(p.regs + RX_CR); sr = readl(p.regs + RX_SR);
	addr = readl(p.regs + RX_ADDR); btt = readl(p.regs + RX_LEN);
	armed = (cr & CR_RUN) && (cr & (BIT(12) | BIT(14))) == (BIT(12) | BIT(14)) && !(cr & CR_RESET) &&
		!(sr & (SR_HALTED | SR_IDLE | SR_SG | SR_ERRORS)) &&
		addr == lower_32_bits(p.rxdma + GUARD) && btt == cap;
	pr_info(TRACE_PREFIX " %s ARM epoch=%u tag=%u cr=%08x sr=%08x addr=%08x btt=%u expected_addr=%08x expected_btt=%zu ns=%llu\n",
		run_id, p.epoch, w->tag, cr, sr, addr, btt, lower_32_bits(p.rxdma + GUARD), cap, (unsigned long long)ktime_get_ns());
	if (!armed || time_after_eq(jiffies, prep_deadline)) { ret = -EIO; goto stop; }
	if (time_after_eq(jiffies, deadline)) { ret = -ETIMEDOUT; goto stop; }
	ret = m6_start(w);
	if (ret || time_after_eq(jiffies, prep_deadline)) { if (!ret) ret = -ETIMEDOUT; goto stop; }
	if (missing) {
		while (time_before(jiffies, deadline) && !completion_done(&p.rxcb.done) &&
		       !completion_done(&p.irq_done) && !READ_ONCE(p.unexpected_irq))
			wait_until(&p.activity, deadline);
		if (completion_done(&p.rxcb.done) || completion_done(&p.irq_done) || READ_ONCE(p.unexpected_irq) ||
		    (readl(p.regs + RX_SR) & (SR_ERRORS | SR_SG | SR_HALTED | SR_IDLE))) {
			ret = -EIO;
			goto stop;
		}
		pr_info(TRACE_PREFIX " %s DEADLINE epoch=%u tag=%u ns=%llu tx_issued=0\n", run_id, p.epoch, w->tag, (unsigned long long)ktime_get_ns());
		writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
		readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
		synchronize_irq(p.irq);
		writel(ASR_M6_CMD_ABORT, p.m6 + ASR_M6_REG_COMMAND);
		goto stop;
	}
	if (time_after_eq(jiffies, deadline)) { ret = -ETIMEDOUT; goto stop; }
	if (completion_done(&p.irq_done) || READ_ONCE(p.unexpected_irq) ||
	    (readl(p.m6 + ASR_M6_REG_STATUS) & (ASR_M6_STATUS_ERROR | ASR_M6_STATUS_ABORTED | ASR_M6_STATUS_DONE))) {
		ret = -EIO; goto stop;
	}
	pr_info(TRACE_PREFIX " %s TX_BEGIN epoch=%u tag=%u ns=%llu\n", run_id, p.epoch, w->tag, (unsigned long long)ktime_get_ns());
	ret = submit(p.tx, p.txdma + GUARD, w->in_len, DMA_MEM_TO_DEV, &p.txcb);
	if (ret) goto stop;
	pr_info(TRACE_PREFIX " %s TX_ISSUE epoch=%u tag=%u cookie=%d ns=%llu\n", run_id, p.epoch, w->tag, p.txcb.cookie, (unsigned long long)ktime_get_ns());
	while (time_before(jiffies, deadline)) {
		if (READ_ONCE(p.unexpected_irq) ||
		    (completion_done(&p.txcb.done) && (!p.txcb.result_valid || p.txcb.result != DMA_TRANS_NOERROR)) ||
		    (completion_done(&p.rxcb.done) && (!p.rxcb.result_valid || p.rxcb.result != DMA_TRANS_NOERROR)))
			break;
		if (completion_done(&p.irq_done) && (p.irq_status != ASR_M6_IRQ_DONE || p.irq_error))
			break;
		if (completion_done(&p.txcb.done) && completion_done(&p.rxcb.done) && completion_done(&p.irq_done))
			break;
		wait_until(&p.activity, deadline);
	}
	tx = completion_done(&p.txcb.done) && p.txcb.result_valid &&
		p.txcb.result == DMA_TRANS_NOERROR && dma_async_is_tx_complete(p.tx, p.txcb.cookie, NULL, NULL) == DMA_COMPLETE;
	rx = completion_done(&p.rxcb.done) && p.rxcb.result_valid &&
		p.rxcb.result == DMA_TRANS_NOERROR && dma_async_is_tx_complete(p.rx, p.rxcb.cookie, NULL, NULL) == DMA_COMPLETE;
	irq = completion_done(&p.irq_done);
	cr = readl(p.regs + TX_SR); sr = readl(p.regs + RX_SR); actual = readl(p.regs + RX_LEN);
	state = readl(p.m6 + ASR_M6_REG_STATUS); ev = readl(p.m6 + ASR_M6_REG_IRQ_STATUS);
	in_count = readl(p.m6 + ASR_M6_REG_IN_BYTES_ACCEPTED); out_count = readl(p.m6 + ASR_M6_REG_OUT_BYTES_ACCEPTED);
	pr_info(TRACE_PREFIX " %s COMPLETE epoch=%u tag=%u tx_sr=%08x rx_sr=%08x actual=%u irq=%08x irq_state=%08x irq_tag=%08x status=%08x in=%u out=%u\n",
		run_id, p.epoch, w->tag, cr, sr, actual, p.irq_status, p.irq_state, p.irq_tag, state, in_count, out_count);
	if (time_after_eq(jiffies, deadline) || READ_ONCE(p.unexpected_irq) || !tx || !rx || !irq || p.irq_status != ASR_M6_IRQ_DONE || p.irq_tag != w->tag || p.irq_error ||
	    state != ASR_M6_STATUS_DONE || ev != ASR_M6_IRQ_DONE ||
	    in_count != w->in_len || out_count != w->out_len ||
	    readl(p.m6 + ASR_M6_REG_ACTIVE_TAG) != w->tag || readl(p.m6 + ASR_M6_REG_ERROR_CODE) ||
	    !(cr & SR_IDLE) || !(sr & SR_IDLE) || (cr & (SR_ERRORS | SR_SG | SR_HALTED)) ||
	    (sr & (SR_ERRORS | SR_SG | SR_HALTED)) || actual != w->out_len)
		ret = -EIO;
	if (!ret) {
		dma_rmb();
		for (i = 0; i < BUF_SIZE; i++) {
#ifdef ASR_PROJECTION_REPLAY
			u8 tx_expected = i >= GUARD && i < GUARD + w->in_len ? projection_tx(w)[i - GUARD] : 0xa5;
			u8 rx_expected = i >= GUARD && i < GUARD + w->out_len ? projection_golden(w)[i - GUARD] : 0xa5;
#else
			u8 tx_expected = i >= GUARD && i < GUARD + w->in_len ? pattern(i - GUARD, w->tag) : 0xa5;
			u8 rx_expected = i >= GUARD && i < GUARD + w->out_len ? pattern(i - GUARD, w->tag) : 0xa5;
#endif
			if (p.txbuf[i] != tx_expected || p.rxbuf[i] != rx_expected) { guards = false; ret = -EIO; break; }
		}
		if (!ret) {
#ifdef ASR_PROJECTION_REPLAY
			golden = true;
#endif
		}
		if (time_after_eq(jiffies, deadline)) ret = -ETIMEDOUT;
	}
	if (!ret) {
		dmaengine_synchronize(p.tx); dmaengine_synchronize(p.rx);
		synchronize_irq(p.irq);
		writel(ASR_M6_IRQ_DONE, p.m6 + ASR_M6_REG_IRQ_STATUS);
		if (readl_poll_timeout(p.m6 + ASR_M6_REG_STATUS, state,
			!state && !readl(p.m6 + ASR_M6_REG_IRQ_STATUS), 10, 100000))
			ret = -EIO;
	}
stop:
	if (missing || ret) {
		writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
		readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
		synchronize_irq(p.irq);
		if (readl(p.m6 + ASR_M6_REG_STATUS) & ASR_M6_STATUS_BUSY)
			writel(ASR_M6_CMD_ABORT, p.m6 + ASR_M6_REG_COMMAND);
		if (!stop_and_prove()) { p.quarantine = true; return -EBUSY; }
		if (ret) {
			/* DMA is stopped: retire/mask the old interrupt before cleanup. */
			reset_local();
			return ret;
		}
		if (missing && !ret) {
			if (readl_poll_timeout(p.m6 + ASR_M6_REG_STATUS, state,
				!(state & ASR_M6_STATUS_BUSY), 100, 1000000) ||
			    state != ASR_M6_STATUS_ABORTED || completion_done(&p.rxcb.done) ||
			    readl(p.m6 + ASR_M6_REG_IRQ_STATUS) != ASR_M6_IRQ_ABORTED ||
			    readl(p.m6 + ASR_M6_REG_ERROR_CODE) ||
			    readl(p.m6 + ASR_M6_REG_IN_BYTES_ACCEPTED) ||
			    readl(p.m6 + ASR_M6_REG_OUT_BYTES_ACCEPTED)) ret = -EIO;
			pr_info(TRACE_PREFIX " %s ABORT tag=%u status=%08x rx_callback=%d\n",
				run_id, w->tag, state, completion_done(&p.rxcb.done));
			if (ret) reset_local();
		}
	}
	if (!missing && !ret)
#ifdef ASR_PROJECTION_REPLAY
		pr_info(RESULT_PREFIX " %s %s block=%u shape=%u work=%u in=%u out=%u actual=%u armed=%d start=1 tx=%d rx=%d m6=%d golden=%d guards=%d pass=1\n",
			run_id, retry ? "RETRY projection=ffn3" : (w->block == ASR_M6_WORK_OUT_0_BLOCK_ID ? "OUT" : "FFN3"),
			w->block, w->shape, w->work, w->in_len, w->out_len, actual, armed, tx, rx, irq, golden, guards);
#else
		pr_info(RESULT_PREFIX " %s %s in=%u out=%u actual=%u armed=%d start=1 tx=%d rx=%d pl=%d guards=%d pass=1\n",
			run_id, retry ? "RETRY" : (w->in_len == ASR_M6_WORK_SYNTH_FULL_EXPECT_IN_BYTES ? "FULL" : "TAIL"),
			w->in_len, w->out_len, actual, armed, tx, rx, irq, guards);
#endif
	return ret;
}

static bool timeout_guards(const struct work_case *w)
{
	size_t i;

	dma_rmb();
	if (completion_done(&p.rxcb.done)) return false;
	for (i = 0; i < BUF_SIZE; i++) {
#ifdef ASR_PROJECTION_REPLAY
		u8 expected = i >= GUARD && i < GUARD + w->in_len ? projection_tx(w)[i - GUARD] : 0xa5;
#else
		u8 expected = i >= GUARD && i < GUARD + w->in_len ? pattern(i - GUARD, w->tag) : 0xa5;
#endif
		if (p.txbuf[i] != expected || p.rxbuf[i] != 0xa5) return false;
	}
	return true;
}

static void cleanup(void)
{
	if (p.irq_requested) free_irq(p.irq, &p);
	if (p.rxbuf) dma_free_coherent(p.dma_dev, BUF_SIZE, p.rxbuf, p.rxdma);
	if (p.txbuf) dma_free_coherent(p.dma_dev, BUF_SIZE, p.txbuf, p.txdma);
	if (p.regs) iounmap(p.regs);
	if (p.m6) iounmap(p.m6);
	if (p.gpio) iounmap(p.gpio);
	if (p.m6_region) release_mem_region(ASR_M6_JOINT_M6_BASE, ASR_M6_JOINT_WINDOW_BYTES);
	if (p.gpio_region) release_mem_region(ASR_M6_JOINT_GPIO_BASE, ASR_M6_JOINT_WINDOW_BYTES);
	if (p.rx) dma_release_channel(p.rx);
	if (p.tx) dma_release_channel(p.tx);
	if (p.dma_dev) put_device(p.dma_dev);
#ifdef ASR_PROJECTION_REPLAY
	if (p.vectors) release_firmware(p.vectors);
#endif
	if (p.consumer) put_device(&p.consumer->dev);
}

static int __init joint_init(void)
{
	struct device_node *node = NULL;
	struct device *txdev, *rxdev;
	struct of_phandle_args provider, irqspec;
	struct resource m6res, gpiores, extra;
	struct work_case cases[] = {
#ifdef ASR_PROJECTION_REPLAY
		{ ASR_M6_WORK_OUT_0_BLOCK_ID, ASR_M6_WORK_OUT_0_SHAPE_ID,
		  ASR_M6_WORK_OUT_0_WORK_ID, ASR_M6_WORK_OUT_0_EXPECT_IN_BYTES,
		  ASR_M6_WORK_OUT_0_EXPECT_OUT_BYTES, 1 },
		{ ASR_M6_WORK_FFN3_0_BLOCK_ID, ASR_M6_WORK_FFN3_0_SHAPE_ID,
		  ASR_M6_WORK_FFN3_0_WORK_ID, ASR_M6_WORK_FFN3_0_EXPECT_IN_BYTES,
		  ASR_M6_WORK_FFN3_0_EXPECT_OUT_BYTES, 2 },
#else
		{ ASR_M6_WORK_SYNTH_FULL_BLOCK_ID, ASR_M6_WORK_SYNTH_FULL_SHAPE_ID,
		  ASR_M6_WORK_SYNTH_FULL_WORK_ID, ASR_M6_WORK_SYNTH_FULL_EXPECT_IN_BYTES,
		  ASR_M6_WORK_SYNTH_FULL_EXPECT_OUT_BYTES, 1 },
		{ ASR_M6_WORK_SYNTH_TAIL_BLOCK_ID, ASR_M6_WORK_SYNTH_TAIL_SHAPE_ID,
		  ASR_M6_WORK_SYNTH_TAIL_WORK_ID, ASR_M6_WORK_SYNTH_TAIL_EXPECT_IN_BYTES,
		  ASR_M6_WORK_SYNTH_TAIL_EXPECT_OUT_BYTES, 2 },
#endif
	};
	int ret;

	if (!enable || !valid_id(run_id)) return -EINVAL;
	spin_lock_init(&p.event_lock);
	p.epoch = 1;
	if (strcmp(utsname()->release, "6.12.40-xilinx-g31626ef92ff1")) { ret = -ENODEV; goto fail; }
	ret = validate_dt(&node);
	if (ret) goto fail;
	if (of_address_to_resource(node, 0, &m6res) || of_address_to_resource(node, 1, &gpiores) ||
	    m6res.start != ASR_M6_JOINT_M6_BASE || resource_size(&m6res) != ASR_M6_JOINT_WINDOW_BYTES ||
	    gpiores.start != ASR_M6_JOINT_GPIO_BASE || resource_size(&gpiores) != ASR_M6_JOINT_WINDOW_BYTES ||
	    !of_address_to_resource(node, 2, &extra)) { ret = -EINVAL; goto put_node; }
	if (of_irq_parse_one(node, 0, &irqspec)) { ret = -EINVAL; goto put_node; }
	if (irqspec.args_count != 3 || irqspec.args[0] != 0 || irqspec.args[1] != 31 || irqspec.args[2] != 4) {
		of_node_put(irqspec.np); ret = -EINVAL; goto put_node;
	}
	of_node_put(irqspec.np);
	p.consumer = of_find_device_by_node(node);
	of_node_put(node); node = NULL;
	if (!p.consumer) { ret = -ENODEV; goto fail; }
#ifdef ASR_PROJECTION_REPLAY
	ret = request_firmware(&p.vectors, ASR_P4_REPLAY_FW_NAME, &p.consumer->dev);
	if (ret) goto fail;
	ret = verify_vectors_firmware(p.vectors);
	if (ret) {
		pr_err(TRACE_PREFIX " %s VECTOR_FAIL firmware_sha256=%s result=%d before_hardware_access=1\n",
			run_id, ASR_P4_REPLAY_FW_SHA256, ret);
		goto fail;
	}
	pr_info(TRACE_PREFIX " %s VECTOR firmware=%s bytes=%u sha256=%s sha256_impl=kernel_private:%s manifest_sha256=%s validation_sha256=%s out_tx_sha256=%s out_golden_sha256=%s ffn3_tx_sha256=%s ffn3_golden_sha256=%s\n",
		run_id, ASR_P4_REPLAY_FW_NAME, ASR_P4_REPLAY_FW_BYTES, ASR_P4_REPLAY_FW_SHA256,
		ASR_P4_REPLAY_SHA256_SOURCE_SHA256, ASR_P4_REPLAY_MANIFEST_SHA256, ASR_P4_REPLAY_VALIDATION_SHA256,
		ASR_P4_OUT_TX_SHA256, ASR_P4_OUT_GOLD_SHA256,
		ASR_P4_FFN3_TX_SHA256, ASR_P4_FFN3_GOLD_SHA256);
#endif
	device_lock(&p.consumer->dev);
	if (p.consumer->dev.driver) { ret = -EBUSY; goto unlock; }
	p.tx = dma_request_chan(&p.consumer->dev, "mm2s");
	if (IS_ERR(p.tx)) { ret = PTR_ERR(p.tx); p.tx = NULL; goto unlock; }
	p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
	if (IS_ERR(p.rx)) { ret = PTR_ERR(p.rx); p.rx = NULL; goto unlock; }
	txdev = dmaengine_get_dma_device(p.tx); rxdev = dmaengine_get_dma_device(p.rx);
	if (!txdev || txdev != rxdev || !txdev->of_node ||
	    !of_device_is_compatible(txdev->of_node, "xlnx,axi-dma-1.00.a") ||
	    !of_node_name_eq(txdev->of_node, "dma") || !txdev->driver ||
	    strcmp(txdev->driver->name, "xilinx-vdma")) { ret = -ENODEV; goto unlock; }
	if (of_parse_phandle_with_args(p.consumer->dev.of_node, "dmas", "#dma-cells", 0, &provider)) { ret = -ENODEV; goto unlock; }
	ret = provider.np == txdev->of_node ? 0 : -ENODEV;
	of_node_put(provider.np);
	if (ret) goto unlock;
	p.dma_dev = get_device(txdev);
	p.m6_region = request_mem_region(ASR_M6_JOINT_M6_BASE, ASR_M6_JOINT_WINDOW_BYTES, "asr-m6-joint");
	if (!p.m6_region) { ret = -EBUSY; goto unlock; }
	p.gpio_region = request_mem_region(ASR_M6_JOINT_GPIO_BASE, ASR_M6_JOINT_WINDOW_BYTES, "asr-m6-joint-reset");
	if (!p.gpio_region) { ret = -EBUSY; goto unlock; }
	p.m6 = ioremap(ASR_M6_JOINT_M6_BASE, ASR_M6_JOINT_WINDOW_BYTES);
	p.gpio = ioremap(ASR_M6_JOINT_GPIO_BASE, ASR_M6_JOINT_WINDOW_BYTES);
	p.regs = ioremap(BASE, SIZE);
	if (!p.m6 || !p.gpio || !p.regs) { ret = -ENOMEM; goto unlock; }
	if (readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS) != ASR_M6_JOINT_FIXTURE_ID || !m6_reset_state()) { ret = -ENODEV; goto unlock; }
	pr_info(TRACE_PREFIX " %s IDENTITY fixture=%08x ip=%08x abi=%08x build=%08x config=%08x reset_state=1\n",
		run_id, TRACE_FIXTURE, ASR_M6_IP_ID, ASR_M6_ABI_VERSION, ASR_M6_BUILD_ID, ASR_M6_CONFIG_ID);
	p.irq = platform_get_irq(p.consumer, 0);
	if (p.irq < 0) { ret = p.irq; goto unlock; }
	init_completion(&p.irq_done);
	init_completion(&p.activity);
	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	ret = request_irq(p.irq, joint_irq, 0, "asr-m6-joint", &p);
	if (ret) goto unlock;
	p.irq_requested = true;
	p.txbuf = dma_alloc_coherent(p.dma_dev, BUF_SIZE, &p.txdma, GFP_KERNEL);
	p.rxbuf = dma_alloc_coherent(p.dma_dev, BUF_SIZE, &p.rxdma, GFP_KERNEL);
	if (!p.txbuf || !p.rxbuf) { ret = -ENOMEM; goto unlock; }
	if (upper_32_bits((u64)p.txdma + BUF_SIZE - 1) || upper_32_bits((u64)p.rxdma + BUF_SIZE - 1) ||
	    !IS_ALIGNED(p.txdma + GUARD, 8) || !IS_ALIGNED(p.rxdma + GUARD, 8)) { ret = -ERANGE; goto unlock; }
	if (!ready_to_start()) { ret = -EIO; goto unlock; }
	__module_get(THIS_MODULE); p.pinned = true;
	ret = run_work(&cases[0], false, false);
	if (ret) goto unlock;
	ret = run_work(&cases[1], false, false);
	if (ret) goto unlock;
	cases[1].tag = 3;
	ret = run_work(&cases[1], true, false);
	if (ret) goto unlock;
	if (!reset_local()) { ret = -EIO; goto unlock; }
	if (!timeout_guards(&cases[1])) { ret = -EIO; goto unlock; }
#ifdef ASR_PROJECTION_REPLAY
	pr_info(RESULT_PREFIX " %s ABORT projection=ffn3 armed=1 start=1 tx_issued=0 aborted=1 halted=1 local_reset=1 poison=1 pass=1\n", run_id);
#else
	pr_info(RESULT_PREFIX " %s TIMEOUT armed=1 start=1 tx_issued=0 aborted=1 halted=1 local_reset=1 guards=1 pass=1\n", run_id);
#endif
	dma_release_channel(p.rx); p.rx = NULL;
	dma_release_channel(p.tx); p.tx = NULL;
	p.tx = dma_request_chan(&p.consumer->dev, "mm2s");
	if (IS_ERR(p.tx)) { ret = PTR_ERR(p.tx); p.tx = NULL; goto unlock; }
	p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
	if (IS_ERR(p.rx)) { ret = PTR_ERR(p.rx); p.rx = NULL; goto unlock; }
	if (dmaengine_get_dma_device(p.tx) != p.dma_dev || dmaengine_get_dma_device(p.rx) != p.dma_dev || !ready_to_start()) { ret = -EIO; goto unlock; }
	p.epoch = 2;
	cases[1].tag = 4;
	ret = run_work(&cases[1], false, true);
	if (!ret && !stop_and_prove()) { p.quarantine = true; ret = -EBUSY; }
	if (!ret && !reset_local()) ret = -EIO;
	if (!ret) {
		dma_free_coherent(p.dma_dev, BUF_SIZE, p.rxbuf, p.rxdma); p.rxbuf = NULL;
		dma_free_coherent(p.dma_dev, BUF_SIZE, p.txbuf, p.txdma); p.txbuf = NULL;
		pr_info(RESULT_PREFIX " %s FINAL_STOP halted=1 local_reset=1 callbacks_drained=1 buffers_freed=1 pass=1\n", run_id);
	}
unlock:
	device_unlock(&p.consumer->dev);
fail:
	result = ret;
	if (p.quarantine) {
		pr_err(RESULT_PREFIX " %s QUARANTINE result=%d resources retained; stop unproven\n", run_id, ret);
		return 0;
	}
	cleanup();
	if (p.pinned) module_put(THIS_MODULE);
	memset(&p, 0, sizeof(p));
	if (ret) pr_err(RESULT_PREFIX " %s FAIL result=%d\n", run_id, ret);
	else pr_info(RESULT_PREFIX " %s PASS\n", run_id);
	return 0;
put_node:
	of_node_put(node);
	goto fail;
}
static void __exit joint_exit(void) { }
module_init(joint_init);
module_exit(joint_exit);
MODULE_LICENSE("GPL");
#ifdef ASR_PROJECTION_REPLAY
MODULE_DESCRIPTION("P4-005 fixed P1-006 projection DMA replay probe");
#else
MODULE_DESCRIPTION("P3-004 synthetic M6 and DMAEngine joint probe");
#endif

