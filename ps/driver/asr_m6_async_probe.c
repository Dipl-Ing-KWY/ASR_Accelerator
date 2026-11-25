// SPDX-License-Identifier: GPL-2.0
/* P3-004 test-only asynchronous probe; no production UAPI. */
#include <linux/completion.h>
#include <linux/fs.h>
#include <linux/hrtimer.h>
#include <linux/miscdevice.h>
#include <linux/mutex.h>
#include <linux/kref.h>
#include <linux/poll.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/workqueue.h>
#include <linux/wait.h>
#include "asr_completion.h"
#include "asr_m6_async_test.h"
#include <linux/interrupt.h>
#include <linux/ioport.h>
#include <linux/of_irq.h>
#include <linux/ktime.h>
#include <linux/spinlock.h>
#include "asr_m6_control_generated.h"
#include "asr_m6_joint_board_generated.h"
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
#define MAX_LEN 24
#define BUF_SIZE 96
#define TIMEOUT_MS 2000
#define MISSING_MS 50

static bool enable;
module_param(enable, bool, 0400);
static char *run_id;
module_param(run_id, charp, 0400);
struct async_job;
struct callback_state {
	dma_cookie_t cookie;
	bool seen, held;
	struct async_job *job;
	u32 source;
	struct asr_completion_work_id id;
};
struct probe_state {
	struct platform_device *consumer;
	struct dma_chan *tx, *rx;
	struct device *dma_dev;
	void __iomem *regs, *m6, *gpio;
	struct resource *m6_region, *gpio_region;
	int irq;
	bool irq_requested, irq_disabled;
	u8 *txbuf, *rxbuf;
	dma_addr_t txdma, rxdma;
	struct callback_state txcb, rxcb;
	bool quarantine;
	struct async_job *job;
};
static struct probe_state p;
static irqreturn_t async_irq(int irq, void *data);
static bool job_cancelled(struct async_job *j);
static bool refresh_running(struct async_job *j, const char *action);

struct async_job {
	struct kref ref;
	spinlock_t lock;
	struct mutex config_lock;
	wait_queue_head_t changed;
	struct work_struct execute, recover, finish;
	struct hrtimer timer;
	struct completion executor_done;
	struct asr_completion_state core;
	struct asr_completion_work work;
	struct asr_completion_work_id irq_id;
	struct asr_completion_event envelopes[3];
	u64 envelope_capture_ns[3];
	struct asr_m6_async_status st;
	u32 gates, pending, captured, active, recovery_queued;
	bool timer_started, executor_done_flag, stopped, reset, pin_held;
	bool stop_owned;
	bool success_pending, recovery_gate_waiting, delivery_gate_waiting;
	u8 aggregate[21];
	u32 tags[2];
};
struct async_file {
	struct async_job *owned;
	u64 seen_seq, seen_token;
	bool started;
};
static DEFINE_MUTEX(slot_lock);
static DECLARE_WAIT_QUEUE_HEAD(device_changed);
static struct async_job *slot;
static u64 next_token, next_epoch;
static u32 next_tag;
static bool fixture_offline;
static struct miscdevice async_misc;
static struct workqueue_struct *async_wq;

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
		pr_err("ASR_P3004_M6_ASYNC_TRACE %s DT_FAIL root=%pOF compatible_count=%d zynq=%d\n", run_id,
		       root, root ? of_property_count_strings(root, "compatible") : -1,
		       root ? of_device_is_compatible(root, "xlnx,zynq-7000") : 0);
		goto out_root;
	}
	n = of_find_compatible_node(NULL, NULL, "asr,navigator-m6-joint-v1");
	if (!n) {
		pr_err("ASR_P3004_M6_ASYNC_TRACE %s DT_FAIL missing_consumer\n", run_id);
		goto out_root;
	}
	other = of_find_compatible_node(of_node_get(n), NULL, "asr,navigator-m6-joint-v1");
	if (other) {
		pr_err("ASR_P3004_M6_ASYNC_TRACE %s DT_FAIL duplicate_consumer=%pOF\n", run_id, other);
		of_node_put(other);
		goto out_n;
	}
	if (of_parse_phandle_with_args(n, "dmas", "#dma-cells", 0, &a)) {
		pr_err("ASR_P3004_M6_ASYNC_TRACE %s DT_FAIL tx_phandle\n", run_id);
		goto out_n;
	}
	if (of_parse_phandle_with_args(n, "dmas", "#dma-cells", 1, &b)) {
		pr_err("ASR_P3004_M6_ASYNC_TRACE %s DT_FAIL rx_phandle\n", run_id);
		goto out_a;
	}
	{
		struct resource trace_r = { };
		u32 aw = 0, lw = 0;
		int ar = of_address_to_resource(a.np, 0, &trace_r);
		int av = of_property_read_u32(a.np, "xlnx,addrwidth", &aw);
		int lv = of_property_read_u32(a.np, "xlnx,sg-length-width", &lw);

		pr_info("ASR_P3004_M6_ASYNC_TRACE %s DT consumer=%pOF tx=%pOF/%d/%u rx=%pOF/%d/%u names=%d,%d compatible=%d resource_ret=%d start=%pa end=%pa addrwidth=%d/%u lengthwidth=%d/%u sg=%d\n",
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
		pr_err("ASR_P3004_M6_ASYNC_TRACE %s DT_FAIL provider_properties\n", run_id);
		goto out_b;
	}
	for_each_available_child_of_node(a.np, ch) {
		u32 width = 0;
		int wr = of_property_read_u32(ch, "xlnx,datawidth", &width);

		pr_info("ASR_P3004_M6_ASYNC_TRACE %s DT child=%pOF tx=%d rx=%d width=%d/%u dre=%d\n",
			run_id, ch, of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel"),
			of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel"), wr, width,
			of_property_read_bool(ch, "xlnx,include-dre"));
		if ((!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel") &&
		     !of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel")) ||
		    of_property_read_u32(ch, "xlnx,datawidth", &val) || val != 64 ||
		    of_property_read_bool(ch, "xlnx,include-dre")) {
			pr_err("ASR_P3004_M6_ASYNC_TRACE %s DT_FAIL child_properties\n", run_id);
			of_node_put(ch);
			goto out_b;
		}
		tx_channels += !!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel");
		rx_channels += !!of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel");
		channels++;
	}
	if (channels != 2 || tx_channels != 1 || rx_channels != 1) {
		pr_err("ASR_P3004_M6_ASYNC_TRACE %s DT_FAIL channel_counts=%d/%d/%d\n", run_id, channels, tx_channels, rx_channels);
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

	pr_info("ASR_P3004_M6_ASYNC_TRACE %s READY tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x\n",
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
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s STOP tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x terminate_tx=%d terminate_rx=%d\n",
		run_id, tc, ts, rc, rs, t, r);
	return !t && !r && !poll &&
		!(tc & (CR_RUN | CR_RESET)) && !(rc & (CR_RUN | CR_RESET)) &&
		(ts & SR_HALTED) && (rs & SR_HALTED);
}

static u8 pattern(size_t i, u32 tag)
{
	return (u8)((i * 37 + 19) ^ (i >> 3) ^ tag);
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
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s RESET_STATE ip=%08x abi=%08x build=%08x config=%08x status=%08x irq=%08x enable=%08x block=%08x shape=%08x work=%08x host=%08x expect_in=%08x expect_out=%08x active=%08x in=%08x out=%08x error=%08x hi_before=%08x lo=%08x hi_after=%08x\n",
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
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s RESET before=%08x asserted=%08x released=%08x\n",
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

static int m6_config(const struct work_case *w)
{
	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	synchronize_irq(p.irq);
	if (readl(p.m6 + ASR_M6_REG_STATUS) || readl(p.m6 + ASR_M6_REG_IRQ_STATUS))
		return -EBUSY;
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
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s CONFIG token=%llu epoch=%llu tag=%u block=%08x shape=%08x work=%08x in=%u out=%u irq_enable=7 ns=%llu\n",
		run_id, (unsigned long long)p.job->st.token, (unsigned long long)p.job->st.epoch,
		w->tag, w->block, w->shape, w->work, w->in_len, w->out_len, (unsigned long long)ktime_get_ns());
	return 0;
}

static int m6_start(struct async_job *j, const struct work_case *w)
{
	u32 status = 0, tag = 0;
	unsigned long until = jiffies + msecs_to_jiffies(100);

	if (!refresh_running(j, "START")) return -ECANCELED;
	writel(ASR_M6_CMD_START, p.m6 + ASR_M6_REG_COMMAND);
	do {
		if (job_cancelled(j)) return -ECANCELED;
		tag = readl(p.m6 + ASR_M6_REG_ACTIVE_TAG);
		status = readl(p.m6 + ASR_M6_REG_STATUS);
		if (status & (ASR_M6_STATUS_DONE | ASR_M6_STATUS_ERROR | ASR_M6_STATUS_ABORTED)) return -EIO;
		if (tag == w->tag && (status & ASR_M6_STATUS_BUSY)) {
			pr_info("ASR_P3004_M6_ASYNC_TRACE %s START token=%llu epoch=%llu tag=%u active=%08x status=%08x ns=%llu\n",
				run_id, (unsigned long long)j->st.token, (unsigned long long)j->st.epoch,
				w->tag, tag, status, (unsigned long long)ktime_get_ns());
			return 0;
		}
		usleep_range(100, 200);
	} while (time_before(jiffies, until));
	return -ETIMEDOUT;
}

/* Probe owns the consumer binding for the full lifetime of the module. */
static void release_device_resources(void)
{
	if (p.irq_requested) free_irq(p.irq, &p);
	if (p.regs) iounmap(p.regs);
	if (p.m6) iounmap(p.m6);
	if (p.gpio) iounmap(p.gpio);
	if (p.m6_region) release_mem_region(ASR_M6_JOINT_M6_BASE, SIZE);
	if (p.gpio_region) release_mem_region(ASR_M6_JOINT_GPIO_BASE, SIZE);
	if (p.rx) dma_release_channel(p.rx);
	if (p.tx) dma_release_channel(p.tx);
	if (p.dma_dev) put_device(p.dma_dev);
	if (p.consumer) put_device(&p.consumer->dev);
	memset(&p, 0, sizeof(p));
}

static int acquire_device_resources(struct platform_device *pdev)
{
	struct device_node *node = NULL;
	struct device *txdev, *rxdev;
	struct of_phandle_args provider, irqspec;
	struct resource m6res, gpiores, extra;
	int ret;

	ret = validate_dt(&node);
	if (ret) return ret;
	if (node != pdev->dev.of_node ||
	    of_property_match_string(node, "reg-names", "m6") != 0 ||
	    of_property_match_string(node, "reg-names", "gpio") != 1 ||
	    of_address_to_resource(node, 0, &m6res) || of_address_to_resource(node, 1, &gpiores) ||
	    m6res.start != ASR_M6_JOINT_M6_BASE || resource_size(&m6res) != SIZE ||
	    gpiores.start != ASR_M6_JOINT_GPIO_BASE || resource_size(&gpiores) != SIZE ||
	    !of_address_to_resource(node, 2, &extra)) { ret = -EINVAL; goto out_node; }
	if (of_irq_parse_one(node, 0, &irqspec)) { ret = -EINVAL; goto out_node; }
	if (irqspec.args_count != 3 || irqspec.args[0] != 0 || irqspec.args[1] != 31 || irqspec.args[2] != 4) {
		of_node_put(irqspec.np); ret = -EINVAL; goto out_node;
	}
	of_node_put(irqspec.np);
	p.consumer = pdev;
	get_device(&pdev->dev);
	p.tx = dma_request_chan(&pdev->dev, "mm2s");
	if (IS_ERR(p.tx)) { ret = PTR_ERR(p.tx); p.tx = NULL; goto out_release; }
	p.rx = dma_request_chan(&pdev->dev, "s2mm");
	if (IS_ERR(p.rx)) { ret = PTR_ERR(p.rx); p.rx = NULL; goto out_release; }
	txdev = dmaengine_get_dma_device(p.tx); rxdev = dmaengine_get_dma_device(p.rx);
	if (!txdev || txdev != rxdev || !txdev->of_node ||
	    !of_device_is_compatible(txdev->of_node, "xlnx,axi-dma-1.00.a") ||
	    !of_node_name_eq(txdev->of_node, "dma") || !txdev->driver ||
	    strcmp(txdev->driver->name, "xilinx-vdma")) { ret = -ENODEV; goto out_release; }
	if (of_parse_phandle_with_args(node, "dmas", "#dma-cells", 0, &provider)) { ret = -ENODEV; goto out_release; }
	ret = provider.np == txdev->of_node ? 0 : -ENODEV;
	of_node_put(provider.np);
	if (ret) goto out_release;
	p.dma_dev = get_device(txdev);
	p.m6_region = request_mem_region(ASR_M6_JOINT_M6_BASE, SIZE, "asr-m6-async");
	if (!p.m6_region) { ret = -EBUSY; goto out_release; }
	p.gpio_region = request_mem_region(ASR_M6_JOINT_GPIO_BASE, SIZE, "asr-m6-async-reset");
	if (!p.gpio_region) { ret = -EBUSY; goto out_release; }
	p.m6 = ioremap(ASR_M6_JOINT_M6_BASE, SIZE);
	p.gpio = ioremap(ASR_M6_JOINT_GPIO_BASE, SIZE);
	p.regs = ioremap(BASE, SIZE);
	if (!p.m6 || !p.gpio || !p.regs) { ret = -ENOMEM; goto out_release; }
	if (readl(p.gpio + ASR_M6_JOINT_GPIO_STATUS) != ASR_M6_JOINT_FIXTURE_ID || !m6_reset_state()) {
		ret = -ENODEV; goto out_release;
	}
	p.irq = platform_get_irq(pdev, 0);
	if (p.irq < 0) { ret = p.irq; goto out_release; }
	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	ret = request_irq(p.irq, async_irq, 0, "asr-m6-async", &p);
	if (ret) goto out_release;
	p.irq_requested = true;
	if (!ready_to_start()) { ret = -EIO; goto out_release; }
	of_node_put(node);
	return 0;
out_release:
	release_device_resources();
out_node:
	of_node_put(node);
	return ret;
}

static void job_free(struct kref *ref)
{
	struct async_job *j = container_of(ref, struct async_job, ref);
	kfree(j);
}

/* Caller holds j->lock. The core and the exported ledger change together. */
static void publish_view(struct async_job *j)
{
	struct asr_completion_view v;
	asr_completion_observe(&j->core, &v);
	if (v.device_offline || v.result == ASR_COMPLETION_RESULT_OFFLINE)
		WRITE_ONCE(fixture_offline, true);
	j->st.epoch = v.id.epoch; j->st.phase = v.phase; j->st.result = v.result;
	j->st.reason = v.reason; j->st.first_trigger = v.first_recovery_trigger;
	j->st.work_seq = v.current_work_seq; j->st.work_count = v.work_count;
	j->st.completed_works = v.completed_works; j->st.received_mask = v.received_mask;
	j->st.publication_count = v.publication_count;
	j->st.owner_closed = v.owner_closed; j->st.output_valid = v.output_valid;
	j->st.output_consumable = v.output_consumable; j->st.release_allowed = v.release_allowed;
	j->st.buffers_reusable = v.buffers_reusable; j->st.device_offline = v.device_offline;
	j->st.stale_events = v.stale_events; j->st.late_events = v.late_events;
	j->st.duplicate_events = v.duplicate_events; j->st.conflicting_events = v.conflicting_events;
	j->st.job_deadline_ns = v.job_deadline_ns; j->st.recovery_deadline_ns = v.recovery_deadline_ns;
	j->st.observed_now_ns = ktime_get_ns();
	j->st.captured_mask = j->captured; j->st.pending_mask = j->pending;
	if (v.phase == ASR_COMPLETION_PHASE_RECOVERING)
		j->st.milestones |= ASR_M6_ASYNC_M_RECOVERY_ENTERED;
	if (v.result == ASR_COMPLETION_RESULT_OFFLINE)
		j->st.milestones |= ASR_M6_ASYNC_M_OFFLINE;
	if (v.result != ASR_COMPLETION_RESULT_PENDING)
		j->st.milestones |= ASR_M6_ASYNC_M_PUBLISHED;
	j->st.change_seq++;
	wake_up_all(&j->changed);
	wake_up_all(&device_changed);
}

static void queue_recovery_locked(struct async_job *j)
{
	if (j->core.view.phase == ASR_COMPLETION_PHASE_RECOVERING && !j->recovery_queued) {
		j->recovery_queued = 1;
		j->st.recovery_refs = 1;
		kref_get(&j->ref);
		queue_work(async_wq, &j->recover);
	}
}

static void capture_locked(struct async_job *j, struct asr_completion_event *e, u64 capture_ns)
{
	u32 bit = 1u << (e->source - 1u);
	if (e->outcome != ASR_COMPLETION_EVENT_OK ||
	    ((e->count_valid & ASR_COMPLETION_COUNT_IN) && e->in_bytes != j->work.expect_in_bytes) ||
	    ((e->count_valid & ASR_COMPLETION_COUNT_OUT) && e->out_bytes != j->work.expect_out_bytes)) {
		asr_completion_event(&j->core, e, ktime_get_ns());
		queue_recovery_locked(j); publish_view(j);
		return;
	}
	if (j->captured & bit) {
		if (j->pending & bit) {
			const struct asr_completion_event *old = &j->envelopes[e->source - 1u];
			if (old->outcome != e->outcome || old->cookie != e->cookie ||
			    old->count_valid != e->count_valid || old->in_bytes != e->in_bytes ||
			    old->out_bytes != e->out_bytes || old->reason != e->reason)
				asr_completion_fail(&j->core, &j->core.view.id, ASR_COMPLETION_REASON_CONFLICT, e->raw_status, ktime_get_ns());
		} else asr_completion_event(&j->core, e, ktime_get_ns());
		queue_recovery_locked(j); publish_view(j);
		return;
	}
	j->captured |= bit;
	if (e->outcome == ASR_COMPLETION_EVENT_OK &&
	    j->st.scenario == ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY &&
	    !(j->gates & ASR_M6_ASYNC_GATE_EVENT_DELIVERY)) {
		j->envelopes[e->source - 1u] = *e;
		j->envelope_capture_ns[e->source - 1u] = capture_ns;
		j->pending |= bit;
		j->st.envelope_refs++;
		kref_get(&j->ref);
	} else {
		asr_completion_event(&j->core, e, ktime_get_ns());
	}
	if (j->captured == 7u)
		j->st.milestones |= ASR_M6_ASYNC_M_CALLBACKS_CAPTURED;
	queue_recovery_locked(j);
	publish_view(j);
}

static void async_dma_done(void *arg, const struct dmaengine_result *res)
{
	struct callback_state *cb = arg;
	struct async_job *j = cb->job;
	struct asr_completion_event e = { };
	unsigned long flags;
	u32 tx_cr = readl(p.regs + TX_CR), tx_sr = readl(p.regs + TX_SR);
	u32 rx_cr = readl(p.regs + RX_CR), rx_sr = readl(p.regs + RX_SR);
	u32 sr = cb->source == ASR_COMPLETION_SOURCE_TX ? tx_sr : rx_sr;
	u64 captured_ns = ktime_get_ns();
	enum dma_status cookie_status = dma_async_is_tx_complete(cb->source == ASR_COMPLETION_SOURCE_TX ? p.tx : p.rx,
					 cb->cookie, NULL, NULL);
	bool ok = res && res->result == DMA_TRANS_NOERROR && cookie_status == DMA_COMPLETE &&
		(sr & SR_IDLE) && !(sr & (SR_ERRORS | SR_SG | SR_HALTED));

	e.id = cb->id; e.source = cb->source; e.cookie = cb->cookie;
	if (ok) {
		e.outcome = ASR_COMPLETION_EVENT_OK;
		if (e.source == ASR_COMPLETION_SOURCE_RX) {
			e.count_valid = ASR_COMPLETION_COUNT_OUT;
			e.out_bytes = readl(p.regs + RX_LEN);
		}
	} else {
		e.outcome = ASR_COMPLETION_EVENT_ERROR;
		e.reason = ASR_COMPLETION_REASON_DMA;
		e.raw_status = res ? res->result : DMA_TRANS_ABORTED;
	}
	spin_lock_irqsave(&j->lock, flags);
	if (res && res->result == DMA_TRANS_ABORTED && j->core.view.phase == ASR_COMPLETION_PHASE_RECOVERING) {
		e.outcome = ASR_COMPLETION_EVENT_ABORTED; e.reason = 0;
	}
	if (cb->source == ASR_COMPLETION_SOURCE_TX) j->st.callbacks_seen_tx++;
	else j->st.callbacks_seen_rx++;
	cb->seen = true;
	capture_locked(j, &e, captured_ns);
	spin_unlock_irqrestore(&j->lock, flags);
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s CALLBACK token=%llu epoch=%llu seq=%u source=%u cookie=%d valid=%u result=%u cookie_status=%u cr=%08x sr=%08x tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x capture_ns=%llu ok=%u count=%llu\n",
		run_id, (unsigned long long)j->st.token, (unsigned long long)cb->id.job.epoch, cb->id.work_seq, cb->source, cb->cookie, !!res,
		res ? res->result : DMA_TRANS_ABORTED, cookie_status,
		cb->source == ASR_COMPLETION_SOURCE_TX ? tx_cr : rx_cr, sr,
		tx_cr, tx_sr, rx_cr, rx_sr, (unsigned long long)captured_ns,
		ok, (unsigned long long)e.out_bytes);
}

static irqreturn_t async_irq(int irq, void *data)
{
	struct probe_state *st = data;
	struct async_job *j = READ_ONCE(st->job);
	struct asr_completion_event e = { };
	unsigned long flags;
	u64 captured_ns = ktime_get_ns();
	u32 event = readl(st->m6 + ASR_M6_REG_IRQ_STATUS);
	u32 state, tag, error, in_count, out_count;
	if (!event || !j) return IRQ_NONE;
	state = readl(st->m6 + ASR_M6_REG_STATUS); tag = readl(st->m6 + ASR_M6_REG_ACTIVE_TAG);
	error = readl(st->m6 + ASR_M6_REG_ERROR_CODE);
	in_count = readl(st->m6 + ASR_M6_REG_IN_BYTES_ACCEPTED);
	out_count = readl(st->m6 + ASR_M6_REG_OUT_BYTES_ACCEPTED);
	writel(0, st->m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(st->m6 + ASR_M6_REG_IRQ_ENABLE);
	e.id = j->irq_id; e.id.host_tag = tag; e.source = ASR_COMPLETION_SOURCE_PL;
	if (event == ASR_M6_IRQ_DONE && state == ASR_M6_STATUS_DONE && !error) {
		e.outcome = ASR_COMPLETION_EVENT_OK;
		e.count_valid = ASR_COMPLETION_COUNT_IN | ASR_COMPLETION_COUNT_OUT;
		e.in_bytes = in_count; e.out_bytes = out_count;
	} else {
		e.outcome = ASR_COMPLETION_EVENT_ERROR; e.reason = ASR_COMPLETION_REASON_PL;
		e.raw_status = error ? error : event;
	}
	spin_lock_irqsave(&j->lock, flags);
	j->st.pl_irqs++; j->st.irq_snapshots++;
	if (tag != j->irq_id.host_tag) {
		asr_completion_event(&j->core, &e, ktime_get_ns());
		asr_completion_fail(&j->core, &j->work.id.job, ASR_COMPLETION_REASON_PROTOCOL, tag, ktime_get_ns());
		queue_recovery_locked(j); publish_view(j);
	} else capture_locked(j, &e, captured_ns);
	spin_unlock_irqrestore(&j->lock, flags);
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s IRQ token=%llu epoch=%llu seq=%u tag=%u event=%08x status=%08x error=%08x in=%u out=%u capture_ns=%llu\n",
		run_id, (unsigned long long)j->st.token, (unsigned long long)e.id.job.epoch, e.id.work_seq,
		tag, event, state, error, in_count, out_count, (unsigned long long)captured_ns);
	return IRQ_HANDLED;
}

static enum hrtimer_restart async_timer(struct hrtimer *timer)
{
	struct async_job *j = container_of(timer, struct async_job, timer);
	unsigned long flags;
	u64 now;
	u32 old_phase, old_result, old_gates;
	spin_lock_irqsave(&j->lock, flags);
	now = ktime_get_ns();
	old_phase = j->core.view.phase; old_result = j->core.view.result; old_gates = j->gates;
	asr_completion_tick(&j->core, now);
	if (j->core.view.result == ASR_COMPLETION_RESULT_OFFLINE)
		WRITE_ONCE(fixture_offline, true);
	if (old_result != ASR_COMPLETION_RESULT_OFFLINE && j->core.view.result == ASR_COMPLETION_RESULT_OFFLINE)
		pr_info("ASR_P3004_M6_ASYNC_TRACE %s OFFLINE token=%llu deadline=%llu now=%llu gate=%u buffers=%u bytes=%u pins=%u proof=%u\n",
			run_id, (unsigned long long)j->st.token,
			(unsigned long long)j->core.view.recovery_deadline_ns, (unsigned long long)now,
			j->st.gate_mask, j->st.buffers_live, j->st.buffer_bytes_live, j->st.module_pins, j->st.proof_bits);
	queue_recovery_locked(j);
	if (j->core.view.recovery_deadline_ns &&
	    now >= j->core.view.recovery_deadline_ns &&
	    now - j->core.view.recovery_deadline_ns >= 2000000000ULL) {
		u32 closed = (ASR_M6_ASYNC_GATE_EVENT_DELIVERY | ASR_M6_ASYNC_GATE_RECOVERY) & ~j->gates;
		if ((closed & ASR_M6_ASYNC_GATE_EVENT_DELIVERY) && j->pending) {
			j->gates |= ASR_M6_ASYNC_GATE_EVENT_DELIVERY;
			j->st.auto_gate_opens++;
		}
		if ((closed & ASR_M6_ASYNC_GATE_RECOVERY) && j->recovery_gate_waiting) {
			j->gates |= ASR_M6_ASYNC_GATE_RECOVERY;
			j->st.auto_gate_opens++;
		}
	}
	j->st.gate_mask &= ~(j->gates & (ASR_M6_ASYNC_GATE_EVENT_DELIVERY | ASR_M6_ASYNC_GATE_RECOVERY));
	if (old_phase != j->core.view.phase || old_result != j->core.view.result || old_gates != j->gates)
		publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	hrtimer_forward_now(timer, ms_to_ktime(5));
	return HRTIMER_RESTART;
}

static int submit_async(struct async_job *j, struct dma_chan *chan, dma_addr_t addr,
			size_t len, enum dma_transfer_direction direction,
			struct callback_state *cb, u32 source)
{
	struct dma_async_tx_descriptor *desc;
	enum asr_completion_rc rc;
	unsigned long flags;
	dma_cookie_t cookie;
	u64 issue_ns, return_ns;

	cb->job = j; cb->source = source; cb->id = j->work.id; cb->seen = false; cb->held = true;
	kref_get(&j->ref);
	spin_lock_irqsave(&j->lock, flags);
	j->st.callback_refs++; j->st.context_refs++;
	spin_unlock_irqrestore(&j->lock, flags);
	desc = dmaengine_prep_slave_single(chan, addr, len, direction, DMA_PREP_INTERRUPT | DMA_CTRL_ACK);
	if (!desc) goto fail;
	desc->callback_result = async_dma_done;
	desc->callback_param = cb;
	cookie = dmaengine_submit(desc);
	if (dma_submit_error(cookie)) goto fail;
	cb->cookie = cookie;
	spin_lock_irqsave(&j->lock, flags);
	rc = asr_completion_bind_cookie(&j->core, &j->work.id, source, cookie, ktime_get_ns());
	if (source == ASR_COMPLETION_SOURCE_TX) j->st.tx_cookie = cookie;
	else j->st.rx_cookie = cookie;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (rc != ASR_COMPLETION_RC_OK) return -ECANCELED;
	if (!refresh_running(j, source == ASR_COMPLETION_SOURCE_TX ? "ISSUE_TX" : "ISSUE_RX")) return -ECANCELED;
	dma_wmb();
	issue_ns = ktime_get_ns();
	dma_async_issue_pending(chan);
	return_ns = ktime_get_ns();
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s ISSUE token=%llu seq=%u source=%u cookie=%d ns=%llu return_ns=%llu\n",
		run_id, (unsigned long long)j->st.token, cb->id.work_seq, source, cookie,
		(unsigned long long)issue_ns, (unsigned long long)return_ns);
	return 0;
fail:
	cb->seen = true;
	cb->held = false;
	spin_lock_irqsave(&j->lock, flags);
	if (j->st.callback_refs) j->st.callback_refs--;
	if (j->st.context_refs) j->st.context_refs--;
	spin_unlock_irqrestore(&j->lock, flags);
	kref_put(&j->ref, job_free);
	return -EIO;
}

static bool verify_rx_armed(size_t cap)
{
	u32 cr = readl(p.regs + RX_CR), sr = readl(p.regs + RX_SR);
	u32 addr = readl(p.regs + RX_ADDR), btt = readl(p.regs + RX_LEN);
	bool armed = (cr & CR_RUN) && (cr & (BIT(12) | BIT(14))) == (BIT(12) | BIT(14)) &&
		!(cr & CR_RESET) && !(sr & (SR_HALTED | SR_IDLE | SR_SG | SR_ERRORS)) &&
		addr == lower_32_bits(p.rxdma + GUARD) && btt == cap;
	if (armed)
		pr_info("ASR_P3004_M6_ASYNC_TRACE %s ARM cr=%08x sr=%08x addr=%08x btt=%u expected_addr=%08x expected_btt=%zu\n",
			run_id, cr, sr, addr, btt, lower_32_bits(p.rxdma + GUARD), cap);
	return armed;
}

static bool job_cancelled(struct async_job *j)
{
	return READ_ONCE(j->core.view.phase) == ASR_COMPLETION_PHASE_RECOVERING ||
		READ_ONCE(j->core.view.phase) == ASR_COMPLETION_PHASE_FINISHED;
}

/* A fresh locked deadline check immediately precedes each programming step. */
static bool refresh_running(struct async_job *j, const char *action)
{
	unsigned long flags;
	u32 phase;
	bool ok;
	u64 now;
	spin_lock_irqsave(&j->lock, flags);
	phase = j->core.view.phase;
	now = ktime_get_ns();
	asr_completion_tick(&j->core, now);
	queue_recovery_locked(j);
	ok = j->core.view.phase == ASR_COMPLETION_PHASE_ACTIVE;
	if (ok)
		pr_info("ASR_P3004_M6_ASYNC_TRACE %s PERMIT token=%llu action=%s ns=%llu\n",
			run_id, (unsigned long long)j->st.token, action, (unsigned long long)now);
	if (phase != j->core.view.phase) publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	return ok;
}

/* Call only after DMA callback and IRQ synchronization has actually returned. */
static void retire_contexts(struct async_job *j)
{
	unsigned long flags;
	unsigned int refs = 0;
	spin_lock_irqsave(&j->lock, flags);
	if (p.txcb.job == j && p.txcb.held) { p.txcb.held = false; refs++; }
	if (p.rxcb.job == j && p.rxcb.held) { p.rxcb.held = false; refs++; }
	if (refs <= j->st.callback_refs) j->st.callback_refs -= refs;
	if (j->st.irq_refs) { j->st.irq_refs = 0; refs++; }
	j->st.context_refs = 0;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	while (refs) { refs--; kref_put(&j->ref, job_free); }
}

static void job_fail(struct async_job *j, u32 reason, u32 raw)
{
	unsigned long flags;
	spin_lock_irqsave(&j->lock, flags);
	asr_completion_fail(&j->core, &j->core.view.id, reason, raw, ktime_get_ns());
	queue_recovery_locked(j);
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
}

static int setup_work(struct async_job *j, unsigned int index)
{
	struct work_case wc;
	unsigned long flags;
	u32 tag;
	enum asr_completion_rc rc;
	bool guards_bad = false;

	mutex_lock(&slot_lock);
	if (next_tag == U32_MAX) { mutex_unlock(&slot_lock); return -EOVERFLOW; }
	/* The fixture allocator reserves monotonically increasing tags globally. */
	tag = ++next_tag;
	mutex_unlock(&slot_lock);
	memset(&j->work, 0, sizeof(j->work));
	j->work.id.job.epoch = j->st.epoch;
	j->work.id.job.job_seq = j->st.token;
	j->work.id.work_seq = index; j->work.id.host_tag = tag;
	j->work.work_budget_ns = 5000000000ULL;
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_NORMAL && index == 0) {
		wc.block = ASR_M6_WORK_SYNTH_FULL_BLOCK_ID; wc.shape = ASR_M6_WORK_SYNTH_FULL_SHAPE_ID;
		wc.work = ASR_M6_WORK_SYNTH_FULL_WORK_ID; wc.in_len = ASR_M6_WORK_SYNTH_FULL_EXPECT_IN_BYTES;
		wc.out_len = ASR_M6_WORK_SYNTH_FULL_EXPECT_OUT_BYTES;
	} else {
		wc.block = ASR_M6_WORK_SYNTH_TAIL_BLOCK_ID; wc.shape = ASR_M6_WORK_SYNTH_TAIL_SHAPE_ID;
		wc.work = ASR_M6_WORK_SYNTH_TAIL_WORK_ID; wc.in_len = ASR_M6_WORK_SYNTH_TAIL_EXPECT_IN_BYTES;
		wc.out_len = ASR_M6_WORK_SYNTH_TAIL_EXPECT_OUT_BYTES;
	}
	wc.tag = tag; j->work.expect_in_bytes = wc.in_len; j->work.expect_out_bytes = wc.out_len;
	j->tags[index] = tag;
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s WORK token=%llu seq=%u tag=%u in=%u out=%u cap=%u\n",
		run_id, (unsigned long long)j->st.token, index, tag, wc.in_len, wc.out_len,
		(u32)ALIGN(wc.out_len + 32, 8));
	memset(p.txbuf, 0xa5, BUF_SIZE); memset(p.rxbuf, 0xa5, BUF_SIZE);
	for (u32 i = 0; i < wc.in_len; i++) p.txbuf[GUARD + i] = pattern(i, tag);
	spin_lock_irqsave(&j->lock, flags);
	rc = asr_completion_begin_work(&j->core, &j->work, ktime_get_ns());
	if (rc == ASR_COMPLETION_RC_OK) {
		j->captured = 0; j->pending = 0; j->st.host_tag = tag;
		j->irq_id = j->work.id;
		j->st.context_refs = 1; j->st.irq_refs = 1;
		kref_get(&j->ref);
	}
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (rc != ASR_COMPLETION_RC_OK) return -ECANCELED;
	if (!refresh_running(j, "CONFIG")) return -ECANCELED;
	if (m6_config(&wc)) return -EIO;
	if (!refresh_running(j, "SUBMIT_RX")) return -ECANCELED;
	{
		int submit_ret = submit_async(j, p.rx, p.rxdma + GUARD, ALIGN(wc.out_len + 32, 8), DMA_DEV_TO_MEM,
					      &p.rxcb, ASR_COMPLETION_SOURCE_RX);
		if (submit_ret) return submit_ret;
	}
	{
		unsigned long until = jiffies + msecs_to_jiffies(100);
		bool armed = false;
		do {
			if (job_cancelled(j)) return -ECANCELED;
			if (verify_rx_armed(ALIGN(wc.out_len + 32, 8))) { armed = true; break; }
			usleep_range(100, 200);
		} while (time_before(jiffies, until));
		if (!armed) return -ETIMEDOUT;
	}
	spin_lock_irqsave(&j->lock, flags);
	j->st.rx_armed++; j->st.milestones |= ASR_M6_ASYNC_M_RX_ARMED;
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_CLOSE_RX_ARMED ||
	    j->st.scenario == ASR_M6_ASYNC_SCENARIO_SUPERVISOR_OFFLINE)
		j->st.gate_mask |= ASR_M6_ASYNC_GATE_RX_ARM;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_CLOSE_RX_ARMED ||
	    j->st.scenario == ASR_M6_ASYNC_SCENARIO_SUPERVISOR_OFFLINE) {
		wait_event(j->changed, job_cancelled(j));
		spin_lock_irqsave(&j->lock, flags); j->st.gate_mask &= ~ASR_M6_ASYNC_GATE_RX_ARM; publish_view(j); spin_unlock_irqrestore(&j->lock, flags);
		return -ECANCELED;
	}
	{
		int start_ret = m6_start(j, &wc);
		if (start_ret) return start_ret;
	}
	spin_lock_irqsave(&j->lock, flags);
	j->st.starts_issued++; j->st.milestones |= ASR_M6_ASYNC_M_START_SEEN;
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_CANCEL_AFTER_START)
		j->st.gate_mask |= ASR_M6_ASYNC_GATE_POST_START;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_CANCEL_AFTER_START) {
		wait_event(j->changed, job_cancelled(j));
		spin_lock_irqsave(&j->lock, flags); j->st.gate_mask &= ~ASR_M6_ASYNC_GATE_POST_START; publish_view(j); spin_unlock_irqrestore(&j->lock, flags);
		return -ECANCELED;
	}
	if (!refresh_running(j, "SUBMIT_TX")) return -ECANCELED;
	{
		int submit_ret = submit_async(j, p.tx, p.txdma + GUARD, wc.in_len, DMA_MEM_TO_DEV,
					      &p.txcb, ASR_COMPLETION_SOURCE_TX);
		if (submit_ret) return submit_ret;
	}
	spin_lock_irqsave(&j->lock, flags);
	j->st.tx_issued++; j->st.milestones |= ASR_M6_ASYNC_M_TX_ISSUED;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	wait_event(j->changed, READ_ONCE(j->captured) == 7 || job_cancelled(j));
	if (job_cancelled(j)) return -ECANCELED;
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY) {
		wait_event(j->changed, job_cancelled(j));
		return -ECANCELED;
	}
	if (dma_async_is_tx_complete(p.tx, p.txcb.cookie, NULL, NULL) != DMA_COMPLETE ||
	    dma_async_is_tx_complete(p.rx, p.rxcb.cookie, NULL, NULL) != DMA_COMPLETE ||
	    !(readl(p.regs + TX_SR) & SR_IDLE) || !(readl(p.regs + RX_SR) & SR_IDLE) ||
	    (readl(p.regs + TX_SR) & (SR_ERRORS | SR_SG | SR_HALTED)) ||
	    (readl(p.regs + RX_SR) & (SR_ERRORS | SR_SG | SR_HALTED)) ||
	    readl(p.regs + RX_LEN) != wc.out_len) return -EIO;
	spin_lock_irqsave(&j->lock, flags);
	rc = asr_completion_claim_copy(&j->core, &j->work.id, ktime_get_ns());
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (rc != ASR_COMPLETION_RC_OK) return -ECANCELED;
	dma_rmb();
	for (u32 i = 0; i < BUF_SIZE; i++) {
		u8 tx = (i >= GUARD && i < GUARD + wc.in_len) ? pattern(i - GUARD, tag) : 0xa5;
		u8 rx = (i >= GUARD && i < GUARD + wc.out_len) ? pattern(i - GUARD, tag) : 0xa5;
		if (p.txbuf[i] != tx || p.rxbuf[i] != rx) { guards_bad = true; break; }
	}
	if (!guards_bad)
		memcpy(j->aggregate + (index ? ASR_M6_WORK_SYNTH_FULL_EXPECT_OUT_BYTES : 0), p.rxbuf + GUARD, wc.out_len);
	spin_lock_irqsave(&j->lock, flags);
	if (guards_bad) j->st.guard_failures++;
	asr_completion_copy_done(&j->core, &j->work.id,
		guards_bad ? ASR_COMPLETION_COPY_FAILED : ASR_COMPLETION_COPY_OK, ktime_get_ns());
	queue_recovery_locked(j); publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (guards_bad || job_cancelled(j)) return -ECANCELED;
	dmaengine_synchronize(p.tx); dmaengine_synchronize(p.rx);
	synchronize_irq(p.irq);
	retire_contexts(j);
	writel(ASR_M6_IRQ_DONE, p.m6 + ASR_M6_REG_IRQ_STATUS);
	if (readl(p.m6 + ASR_M6_REG_IRQ_STATUS)) return -EIO;
	spin_lock_irqsave(&j->lock, flags);
	rc = asr_completion_retire_work(&j->core, &j->work.id, ASR_COMPLETION_PROOF_ALL, ktime_get_ns());
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	return rc == ASR_COMPLETION_RC_OK ? 0 : -ECANCELED;
}

static bool reacquire_channels(struct async_job *j)
{
	bool same;
	u32 tc, ts, rc, rs;
	if (p.rx) { dma_release_channel(p.rx); p.rx = NULL; }
	if (p.tx) { dma_release_channel(p.tx); p.tx = NULL; }
	p.tx = dma_request_chan(&p.consumer->dev, "mm2s");
	if (IS_ERR(p.tx)) { p.tx = NULL; return false; }
	p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
	if (IS_ERR(p.rx)) { p.rx = NULL; return false; }
	same = dmaengine_get_dma_device(p.tx) == p.dma_dev && dmaengine_get_dma_device(p.rx) == p.dma_dev;
	tc = readl(p.regs + TX_CR); ts = readl(p.regs + TX_SR);
	rc = readl(p.regs + RX_CR); rs = readl(p.regs + RX_SR);
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s REACQUIRE token=%llu same_device=%u tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x\n",
		run_id, (unsigned long long)j->st.token, same, tc, ts, rc, rs);
	return same && ready_to_start();
}

/* Reserve the unique stop owner briefly; never hold this guard in provider calls. */
static bool reserve_stop(struct async_job *j, bool normal)
{
	unsigned long flags;
	bool ok;
	mutex_lock(&j->config_lock);
	spin_lock_irqsave(&j->lock, flags);
	asr_completion_tick(&j->core, ktime_get_ns());
	queue_recovery_locked(j);
	ok = !j->stop_owned && (!normal || j->core.view.phase == ASR_COMPLETION_PHASE_PUBLISH_READY);
	if (ok) {
		j->stop_owned = true;
		pr_info("ASR_P3004_M6_ASYNC_TRACE %s STOP_OWNER token=%llu normal=%u\n",
			run_id, (unsigned long long)j->st.token, normal);
	}
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	mutex_unlock(&j->config_lock);
	return ok;
}

/* Only the reserved stop owner can call this. */
static bool stop_fixture(struct async_job *j)
{
	unsigned long flags;
	u32 state;
	writel(0, p.m6 + ASR_M6_REG_IRQ_ENABLE);
	readl(p.m6 + ASR_M6_REG_IRQ_ENABLE);
	synchronize_irq(p.irq);
	if (readl(p.m6 + ASR_M6_REG_STATUS) & ASR_M6_STATUS_BUSY)
		writel(ASR_M6_CMD_ABORT, p.m6 + ASR_M6_REG_COMMAND);
	if (!stop_and_prove()) { p.quarantine = true; return false; }
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_CANCEL_AFTER_START && j->st.starts_issued &&
	    (readl_poll_timeout(p.m6 + ASR_M6_REG_STATUS, state,
				!(state & ASR_M6_STATUS_BUSY), 100, 1000000) ||
	     state != ASR_M6_STATUS_ABORTED || readl(p.m6 + ASR_M6_REG_ERROR_CODE) ||
	     readl(p.m6 + ASR_M6_REG_IN_BYTES_ACCEPTED) || readl(p.m6 + ASR_M6_REG_OUT_BYTES_ACCEPTED))) {
		p.quarantine = true; return false;
	}
	spin_lock_irqsave(&j->lock, flags);
	j->st.milestones |= ASR_M6_ASYNC_M_DMA_STOPPED;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (!reset_local()) return false;
	retire_contexts(j);
	spin_lock_irqsave(&j->lock, flags);
	j->st.milestones |= ASR_M6_ASYNC_M_LOCAL_RESET; j->st.reset_count++;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	WRITE_ONCE(p.job, NULL);
	j->stopped = true; j->reset = true;
	return true;
}

static void release_buffers(struct async_job *j)
{
	unsigned long flags;
	if (p.rxbuf) { dma_free_coherent(p.dma_dev, BUF_SIZE, p.rxbuf, p.rxdma); p.rxbuf = NULL; }
	if (p.txbuf) { dma_free_coherent(p.dma_dev, BUF_SIZE, p.txbuf, p.txdma); p.txbuf = NULL; }
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s FREE token=%llu count=2 bytes=192 guards=%u\n",
		run_id, (unsigned long long)j->st.token, !j->st.guard_failures);
	spin_lock_irqsave(&j->lock, flags);
	j->st.buffers_live = 0; j->st.buffer_bytes_live = 0;
	j->st.milestones |= ASR_M6_ASYNC_M_RESOURCES_FREED;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
}

static void finish_job(struct async_job *j, bool recovery_context)
{
	unsigned long flags;
	if (j->timer_started) {
		hrtimer_cancel(&j->timer);
		j->timer_started = false;
		spin_lock_irqsave(&j->lock, flags);
		j->st.timer_refs = 0;
		spin_unlock_irqrestore(&j->lock, flags);
		kref_put(&j->ref, job_free);
	}
	mutex_lock(&slot_lock);
	spin_lock_irqsave(&j->lock, flags);
	if (recovery_context) j->st.recovery_refs = 0;
	else j->st.executor_refs = 0;
	if (!j->st.buffers_live && !j->st.callback_refs && !j->st.irq_refs &&
	    !j->st.context_refs && !j->st.envelope_refs && !j->st.timer_refs &&
	    !j->st.executor_refs && !j->st.recovery_refs) {
		j->st.cleanup_done = 1;
		j->st.module_pins = 0;
		pr_info("ASR_P3004_M6_ASYNC_TRACE %s CLEANUP token=%llu callbacks=0 irq=0 executor=0 recovery=0 timer=0 envelopes=0 contexts=0 pins=0\n",
			run_id, (unsigned long long)j->st.token);
	}
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (j->pin_held && j->st.cleanup_done) { j->pin_held = false; module_put(THIS_MODULE); }
	mutex_unlock(&slot_lock);
}

static void finish_normal(struct work_struct *work)
{
	struct async_job *j = container_of(work, struct async_job, finish);
	flush_work(&j->execute);
	finish_job(j, false);
	kref_put(&j->ref, job_free);
}

static void execute_job(struct work_struct *work)
{
	struct async_job *j = container_of(work, struct async_job, execute);
	unsigned long flags;
	int ret = 0;
	u32 count = j->st.scenario == ASR_M6_ASYNC_SCENARIO_NORMAL ? 2 : 1;

	for (u32 index = 0; index < count; index++) {
		ret = setup_work(j, index);
		if (ret) break;
	}
	if (!ret && count == 2) {
		for (u32 i = 0; i < sizeof(j->aggregate); i++) {
			u8 expected = i < ASR_M6_WORK_SYNTH_FULL_EXPECT_OUT_BYTES ?
				pattern(i, j->tags[0]) : pattern(i - ASR_M6_WORK_SYNTH_FULL_EXPECT_OUT_BYTES, j->tags[1]);
			if (j->aggregate[i] != expected) {
				ret = -EIO;
				spin_lock_irqsave(&j->lock, flags); j->st.guard_failures++; publish_view(j); spin_unlock_irqrestore(&j->lock, flags);
				break;
			}
		}
	}
	if (ret && ret != -ECANCELED) job_fail(j, ASR_COMPLETION_REASON_EXECUTOR, -ret);
	if (!ret) {
		bool stopped = reserve_stop(j, true) && stop_fixture(j);
		bool offline;
		spin_lock_irqsave(&j->lock, flags);
		asr_completion_tick(&j->core, ktime_get_ns());
		queue_recovery_locked(j);
		offline = j->core.view.result == ASR_COMPLETION_RESULT_OFFLINE;
		publish_view(j);
		spin_unlock_irqrestore(&j->lock, flags);
		if (stopped && !offline && reacquire_channels(j)) {
			spin_lock_irqsave(&j->lock, flags);
			j->st.provider_reacquires++;
			asr_completion_publish_success(&j->core, &j->work.id.job, ktime_get_ns());
			queue_recovery_locked(j); publish_view(j);
			spin_unlock_irqrestore(&j->lock, flags);
			if (j->core.view.result == ASR_COMPLETION_RESULT_SUCCESS) release_buffers(j);
		} else if (!offline && !job_cancelled(j)) {
			p.quarantine = true;
			job_fail(j, ASR_COMPLETION_REASON_EXECUTOR, EIO);
		}
	}
	spin_lock_irqsave(&j->lock, flags);
	j->executor_done_flag = true;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	complete_all(&j->executor_done);
	if (!ret && j->core.view.result == ASR_COMPLETION_RESULT_SUCCESS) {
		kref_get(&j->ref);
		queue_work(async_wq, &j->finish);
	}
	kref_put(&j->ref, job_free);
}

static void recover_job(struct work_struct *work)
{
	struct async_job *j = container_of(work, struct async_job, recover);
	unsigned long flags;
	u32 refs;

	wait_for_completion(&j->executor_done);
	flush_work(&j->execute);
	spin_lock_irqsave(&j->lock, flags);
	j->st.executor_refs = 0;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (!j->stopped && !p.quarantine && !reserve_stop(j, false)) {
		p.quarantine = true;
	}
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_SUPERVISOR_OFFLINE) {
		spin_lock_irqsave(&j->lock, flags);
		j->recovery_gate_waiting = true;
		j->st.gate_mask |= ASR_M6_ASYNC_GATE_RECOVERY;
		publish_view(j);
		spin_unlock_irqrestore(&j->lock, flags);
		wait_event(j->changed, READ_ONCE(j->gates) & ASR_M6_ASYNC_GATE_RECOVERY);
		spin_lock_irqsave(&j->lock, flags); j->st.gate_mask &= ~ASR_M6_ASYNC_GATE_RECOVERY; publish_view(j); spin_unlock_irqrestore(&j->lock, flags);
	}
	if (p.quarantine) {
		WRITE_ONCE(fixture_offline, true);
		spin_lock_irqsave(&j->lock, flags);
		j->st.recovery_refs = 0; publish_view(j);
		spin_unlock_irqrestore(&j->lock, flags);
		kref_put(&j->ref, job_free);
		return;
	}
	if (!j->stopped && !stop_fixture(j)) {
		p.quarantine = true; WRITE_ONCE(fixture_offline, true);
		/* Keep the timer, buffers, module and object pinned when stop is unproved. */
		spin_lock_irqsave(&j->lock, flags);
		j->st.recovery_refs = 0; publish_view(j);
		spin_unlock_irqrestore(&j->lock, flags);
		kref_put(&j->ref, job_free);
		return;
	}
	if (!j->st.tx_issued || j->st.scenario == ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY) {
		dma_rmb();
		for (u32 i = 0; i < BUF_SIZE; i++) {
			u8 expected = (i >= GUARD && i < GUARD + j->work.expect_in_bytes) ?
				pattern(i - GUARD, j->work.id.host_tag) : 0xa5;
			u8 rx_expected = j->st.scenario == ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY &&
				i >= GUARD && i < GUARD + j->work.expect_out_bytes ?
				pattern(i - GUARD, j->work.id.host_tag) : 0xa5;
			if (p.txbuf[i] != expected || p.rxbuf[i] != rx_expected) {
				spin_lock_irqsave(&j->lock, flags);
				j->st.guard_failures++;
				asr_completion_fail(&j->core, &j->work.id.job, ASR_COMPLETION_REASON_EXECUTOR, EIO, ktime_get_ns());
				publish_view(j);
				spin_unlock_irqrestore(&j->lock, flags);
				break;
			}
		}
	}
	spin_lock_irqsave(&j->lock, flags);
	asr_completion_tick(&j->core, ktime_get_ns());
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (j->core.view.result != ASR_COMPLETION_RESULT_OFFLINE && !j->st.provider_reacquires) {
		if (!reacquire_channels(j)) {
			p.quarantine = true; WRITE_ONCE(fixture_offline, true);
			spin_lock_irqsave(&j->lock, flags);
			j->st.recovery_refs = 0; publish_view(j);
			spin_unlock_irqrestore(&j->lock, flags);
			kref_put(&j->ref, job_free);
			return;
		}
		spin_lock_irqsave(&j->lock, flags);
		j->st.provider_reacquires++;
		spin_unlock_irqrestore(&j->lock, flags);
	}
	spin_lock_irqsave(&j->lock, flags);
	asr_completion_stop_proof(&j->core, &j->work.id.job, ASR_COMPLETION_PROOF_ALL, ktime_get_ns());
	j->st.proof_bits = ASR_COMPLETION_PROOF_ALL;
	publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	if (j->core.view.release_allowed) release_buffers(j);
	if (j->st.scenario == ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY && j->pending) {
		spin_lock_irqsave(&j->lock, flags);
		j->delivery_gate_waiting = true; publish_view(j);
		spin_unlock_irqrestore(&j->lock, flags);
		wait_event(j->changed, READ_ONCE(j->gates) & ASR_M6_ASYNC_GATE_EVENT_DELIVERY);
		refs = 0;
		spin_lock_irqsave(&j->lock, flags);
		for (u32 i = 0; i < 3; i++) if (j->pending & (1u << i)) {
			asr_completion_event(&j->core, &j->envelopes[i], ktime_get_ns());
			pr_info("ASR_P3004_M6_ASYNC_TRACE %s DELIVER token=%llu source=%u capture_ns=%llu ns=%llu\n",
				run_id, (unsigned long long)j->st.token, i + 1,
				(unsigned long long)j->envelope_capture_ns[i], (unsigned long long)ktime_get_ns());
			j->pending &= ~(1u << i); j->st.envelope_refs--; refs++;
		}
		publish_view(j);
		spin_unlock_irqrestore(&j->lock, flags);
		while (refs) { refs--; kref_put(&j->ref, job_free); }
	}
	finish_job(j, true);
	kref_put(&j->ref, job_free);
}

static struct async_job *lookup_job(u64 token)
{
	struct async_job *j = NULL;
	mutex_lock(&slot_lock);
	if (slot && slot->st.token == token) { j = slot; kref_get(&j->ref); }
	mutex_unlock(&slot_lock);
	return j;
}

static int async_open(struct inode *inode, struct file *file)
{
	struct async_file *f = kzalloc(sizeof(*f), GFP_KERNEL);
	if (!f) return -ENOMEM;
	file->private_data = f;
	return nonseekable_open(inode, file);
}

static int async_release(struct inode *inode, struct file *file)
{
	struct async_file *f = file->private_data;
	struct async_job *j = f->owned;
	unsigned long flags;
	if (j) {
		pr_info("ASR_P3004_M6_ASYNC_TRACE %s RELEASE token=%llu epoch=%llu ns=%llu\n",
			run_id, (unsigned long long)j->st.token, (unsigned long long)j->st.epoch,
			(unsigned long long)ktime_get_ns());
		spin_lock_irqsave(&j->lock, flags);
		asr_completion_close(&j->core, &j->core.view.id, ktime_get_ns());
		j->st.owner_refs = 0; j->st.milestones |= ASR_M6_ASYNC_M_OWNER_RELEASED;
		queue_recovery_locked(j); publish_view(j);
		spin_unlock_irqrestore(&j->lock, flags);
		kref_put(&j->ref, job_free);
	}
	kfree(f);
	return 0;
}

static long async_start(struct async_file *f, void __user *arg)
{
	struct asr_m6_async_start req;
	struct asr_completion_cfg cfg;
	struct async_job *j, *old;
	int ret = 0;
	if (copy_from_user(&req, arg, sizeof(req))) return -EFAULT;
	if (req.size != sizeof(req) || req.version != ASR_M6_ASYNC_VERSION || req.flags || req.token ||
	    req.scenario < ASR_M6_ASYNC_SCENARIO_NORMAL || req.scenario > ASR_M6_ASYNC_SCENARIO_SUPERVISOR_OFFLINE)
		return -EINVAL;
	mutex_lock(&slot_lock);
	if (READ_ONCE(fixture_offline)) { ret = -ENODEV; goto out_unlock; }
	if (f->started || (slot && !READ_ONCE(slot->st.cleanup_done))) { ret = -EBUSY; goto out_unlock; }
	if (next_token == U64_MAX || next_epoch == U64_MAX) { ret = -EOVERFLOW; goto out_unlock; }
	j = kzalloc(sizeof(*j), GFP_KERNEL);
	if (!j) { ret = -ENOMEM; goto out_unlock; }
	kref_init(&j->ref); spin_lock_init(&j->lock); mutex_init(&j->config_lock);
	init_waitqueue_head(&j->changed); init_completion(&j->executor_done);
	INIT_WORK(&j->execute, execute_job); INIT_WORK(&j->recover, recover_job); INIT_WORK(&j->finish, finish_normal);
	hrtimer_init(&j->timer, CLOCK_MONOTONIC, HRTIMER_MODE_REL);
	j->timer.function = async_timer;
	j->st.size = sizeof(j->st); j->st.version = ASR_M6_ASYNC_VERSION;
	j->st.token = next_token + 1; j->st.epoch = next_epoch + 1;
	j->st.scenario = req.scenario; j->st.owner_refs = 1;
	j->st.work_count = req.scenario == ASR_M6_ASYNC_SCENARIO_NORMAL ? 2 : 1;
	memset(&cfg, 0, sizeof(cfg)); cfg.id.epoch = j->st.epoch; cfg.id.job_seq = j->st.token;
	cfg.work_count = j->st.work_count; cfg.job_budget_ns = 10000000000ULL; cfg.recovery_budget_ns = 1000000000ULL;
	if (asr_completion_init(&j->core, &cfg, ktime_get_ns()) != ASR_COMPLETION_RC_OK) { ret = -EIO; goto out_job; }
	p.txbuf = dma_alloc_coherent(p.dma_dev, BUF_SIZE, &p.txdma, GFP_KERNEL);
	p.rxbuf = dma_alloc_coherent(p.dma_dev, BUF_SIZE, &p.rxdma, GFP_KERNEL);
	if (!p.txbuf || !p.rxbuf) { ret = -ENOMEM; goto out_buffers; }
	if (upper_32_bits((u64)p.txdma + BUF_SIZE - 1) || upper_32_bits((u64)p.rxdma + BUF_SIZE - 1) ||
	    !IS_ALIGNED(p.txdma + GUARD, 8) || !IS_ALIGNED(p.rxdma + GUARD, 8)) { ret = -ERANGE; goto out_buffers; }
	req.token = j->st.token;
	if (copy_to_user(arg, &req, sizeof(req))) { ret = -EFAULT; goto out_buffers; }
	next_token++; next_epoch++;
	old = slot; slot = j;
	memset(&p.txcb, 0, sizeof(p.txcb)); memset(&p.rxcb, 0, sizeof(p.rxcb));
	WRITE_ONCE(p.job, j);
	__module_get(THIS_MODULE); j->pin_held = true; j->st.module_pins = 1;
	j->st.buffers_live = 2; j->st.buffer_bytes_live = 2 * BUF_SIZE;
	j->st.executor_refs = 1; j->st.timer_refs = 1;
	j->st.milestones = ASR_M6_ASYNC_M_ACCEPTED;
	if (req.scenario == ASR_M6_ASYNC_SCENARIO_NORMAL) j->gates = ASR_M6_ASYNC_GATE_EVENT_DELIVERY | ASR_M6_ASYNC_GATE_RECOVERY;
	else if (req.scenario != ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY) j->gates |= ASR_M6_ASYNC_GATE_EVENT_DELIVERY;
	if (req.scenario != ASR_M6_ASYNC_SCENARIO_SUPERVISOR_OFFLINE) j->gates |= ASR_M6_ASYNC_GATE_RECOVERY;
	if (req.scenario == ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY)
		j->st.gate_mask = ASR_M6_ASYNC_GATE_EVENT_DELIVERY;
	f->started = true; f->owned = j; kref_get(&j->ref);
	pr_info("ASR_P3004_M6_ASYNC_TRACE %s JOB token=%llu epoch=%llu scenario=%u works=%u\n",
		run_id, (unsigned long long)j->st.token, (unsigned long long)j->st.epoch, req.scenario, j->st.work_count);
	kref_get(&j->ref); /* executor */
	kref_get(&j->ref); /* timer */
	j->timer_started = true;
	spin_lock_irq(&j->lock); publish_view(j); spin_unlock_irq(&j->lock);
	hrtimer_start(&j->timer, ms_to_ktime(5), HRTIMER_MODE_REL);
	queue_work(async_wq, &j->execute);
	if (old) kref_put(&old->ref, job_free);
	mutex_unlock(&slot_lock);
	return 0;
out_buffers:
	if (p.rxbuf) { dma_free_coherent(p.dma_dev, BUF_SIZE, p.rxbuf, p.rxdma); p.rxbuf = NULL; }
	if (p.txbuf) { dma_free_coherent(p.dma_dev, BUF_SIZE, p.txbuf, p.txdma); p.txbuf = NULL; }
out_job:
	kref_put(&j->ref, job_free);
out_unlock:
	mutex_unlock(&slot_lock);
	return ret;
}

static long async_query(struct async_file *f, void __user *arg)
{
	struct asr_m6_async_status req, snap;
	struct async_job *j;
	unsigned long flags;
	const u8 *extra;
	if (copy_from_user(&req, arg, sizeof(req))) return -EFAULT;
	if (req.size != sizeof(req) || req.version != ASR_M6_ASYNC_VERSION) return -EINVAL;
	extra = (const u8 *)&req.epoch;
	for (size_t i = 0; i < sizeof(req) - offsetof(struct asr_m6_async_status, epoch); i++)
		if (extra[i]) return -EINVAL;
	j = lookup_job(req.token);
	if (!j) return -ENOENT;
	spin_lock_irqsave(&j->lock, flags);
	snap = j->st;
	snap.observed_now_ns = ktime_get_ns();
	spin_unlock_irqrestore(&j->lock, flags);
	if (copy_to_user(arg, &snap, sizeof(snap))) { kref_put(&j->ref, job_free); return -EFAULT; }
	f->seen_seq = snap.change_seq;
	f->seen_token = snap.token;
	kref_put(&j->ref, job_free);
	return 0;
}

static long async_cancel(void __user *arg)
{
	struct asr_m6_async_token req;
	struct async_job *j;
	struct asr_completion_view before;
	unsigned long flags;
	if (copy_from_user(&req, arg, sizeof(req))) return -EFAULT;
	if (req.size != sizeof(req) || req.version != ASR_M6_ASYNC_VERSION) return -EINVAL;
	j = lookup_job(req.token);
	if (!j) return -ENOENT;
	spin_lock_irqsave(&j->lock, flags);
	before = j->core.view;
	asr_completion_cancel(&j->core, &j->core.view.id, ktime_get_ns());
	queue_recovery_locked(j);
	if (memcmp(&before, &j->core.view, sizeof(before))) publish_view(j);
	spin_unlock_irqrestore(&j->lock, flags);
	kref_put(&j->ref, job_free);
	return 0;
}

static long async_gate(void __user *arg)
{
	struct asr_m6_async_gate req;
	struct async_job *j;
	unsigned long flags;
	int ret = 0;
	if (copy_from_user(&req, arg, sizeof(req))) return -EFAULT;
	if (req.size != sizeof(req) || req.version != ASR_M6_ASYNC_VERSION || req.reserved ||
	    (req.mask != ASR_M6_ASYNC_GATE_EVENT_DELIVERY && req.mask != ASR_M6_ASYNC_GATE_RECOVERY)) return -EINVAL;
	j = lookup_job(req.token);
	if (!j) return -ENOENT;
	spin_lock_irqsave(&j->lock, flags);
	if ((req.mask == ASR_M6_ASYNC_GATE_EVENT_DELIVERY && j->st.scenario != ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY) ||
	    (req.mask == ASR_M6_ASYNC_GATE_RECOVERY && j->st.scenario != ASR_M6_ASYNC_SCENARIO_SUPERVISOR_OFFLINE)) ret = -EINVAL;
	else if (!(j->gates & req.mask)) {
		if ((req.mask == ASR_M6_ASYNC_GATE_EVENT_DELIVERY &&
		     (!j->core.view.owner_closed || j->core.view.result == ASR_COMPLETION_RESULT_PENDING)) ||
		    (req.mask == ASR_M6_ASYNC_GATE_RECOVERY && j->core.view.result != ASR_COMPLETION_RESULT_OFFLINE)) ret = -EAGAIN;
		else { j->gates |= req.mask; j->st.gate_mask &= ~req.mask; publish_view(j); }
	}
	spin_unlock_irqrestore(&j->lock, flags);
	kref_put(&j->ref, job_free);
	return ret;
}

static long async_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	void __user *ptr = (void __user *)arg;
	switch (cmd) {
	case ASR_M6_ASYNC_IOC_START: return async_start(file->private_data, ptr);
	case ASR_M6_ASYNC_IOC_QUERY: return async_query(file->private_data, ptr);
	case ASR_M6_ASYNC_IOC_CANCEL: return async_cancel(ptr);
	case ASR_M6_ASYNC_IOC_OPEN_GATE: return async_gate(ptr);
	default: return -ENOTTY;
	}
}

static __poll_t async_poll(struct file *file, poll_table *wait)
{
	struct async_file *f = file->private_data;
	struct async_job *j;
	unsigned long flags;
	__poll_t mask = 0;
	poll_wait(file, &device_changed, wait);
	mutex_lock(&slot_lock);
	j = slot;
	if (j) kref_get(&j->ref);
	mutex_unlock(&slot_lock);
	if (!j) return 0;
	spin_lock_irqsave(&j->lock, flags);
	if (f->seen_token != j->st.token || f->seen_seq != j->st.change_seq) mask |= EPOLLIN | EPOLLRDNORM;
	if (j->st.device_offline) mask |= EPOLLERR;
	spin_unlock_irqrestore(&j->lock, flags);
	kref_put(&j->ref, job_free);
	return mask;
}

static const struct file_operations async_fops = {
	.owner = THIS_MODULE, .open = async_open, .release = async_release,
	.unlocked_ioctl = async_ioctl,
#ifdef CONFIG_COMPAT
	.compat_ioctl = compat_ptr_ioctl,
#endif
	.poll = async_poll,
};

static int async_bind(struct platform_device *pdev)
{
	int ret = acquire_device_resources(pdev);
	if (ret) return ret;
	async_misc.minor = MISC_DYNAMIC_MINOR;
	async_misc.name = "asr-m6-async-test";
	async_misc.fops = &async_fops;
	async_misc.parent = &pdev->dev;
	async_misc.mode = 0600;
	ret = misc_register(&async_misc);
	if (ret) release_device_resources();
	return ret;
}

static void async_remove(struct platform_device *pdev)
{
	bool retain;
	misc_deregister(&async_misc);
	mutex_lock(&slot_lock);
	WRITE_ONCE(fixture_offline, true);
	retain = p.quarantine || (slot && !READ_ONCE(slot->st.cleanup_done));
	if (retain) {
		p.quarantine = true;
		if (!slot || !READ_ONCE(slot->pin_held)) __module_get(THIS_MODULE);
	}
	mutex_unlock(&slot_lock);
	if (retain) return;
	release_device_resources();
}

static const struct of_device_id async_match[] = {
	{ .compatible = "asr,navigator-m6-joint-v1" }, { }
};
MODULE_DEVICE_TABLE(of, async_match);
static struct platform_driver async_driver = {
	.probe = async_bind, .remove = async_remove,
	.driver = { .name = "asr-m6-async-test", .of_match_table = async_match, .suppress_bind_attrs = true },
};

static int __init async_init(void)
{
	int ret;
	if (!enable || !valid_id(run_id)) return -EINVAL;
	if (strcmp(utsname()->release, "6.12.40-xilinx-g31626ef92ff1")) return -ENODEV;
	async_wq = alloc_workqueue("asr_m6_async", WQ_UNBOUND | WQ_MEM_RECLAIM, 0);
	if (!async_wq) return -ENOMEM;
	ret = platform_driver_register(&async_driver);
	if (ret) destroy_workqueue(async_wq);
	return ret;
}

static void __exit async_exit(void)
{
	struct async_job *j;
	mutex_lock(&slot_lock); j = slot; slot = NULL; mutex_unlock(&slot_lock);
	if (j) {
		hrtimer_cancel(&j->timer);
		flush_work(&j->execute); flush_work(&j->recover); flush_work(&j->finish);
		kref_put(&j->ref, job_free);
	}
	destroy_workqueue(async_wq);
	platform_driver_unregister(&async_driver);
}
module_init(async_init);
module_exit(async_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("P3-004 isolated asynchronous M6 DMA test probe");

