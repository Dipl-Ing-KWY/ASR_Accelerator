// SPDX-License-Identifier: GPL-2.0
/* P3-004 test-only DMAEngine transport probe; no production UAPI. */
#include <linux/completion.h>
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

#define BASE 0x40400000
#define SIZE 0x10000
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
};
struct probe_state {
	struct platform_device *consumer;
	struct dma_chan *tx, *rx;
	struct device *dma_dev;
	void __iomem *regs;
	u8 *txbuf, *rxbuf;
	dma_addr_t txdma, rxdma;
	struct callback_state txcb, rxcb;
	bool quarantine, pinned;
};
static struct probe_state p;

static void done_cb(void *arg, const struct dmaengine_result *res)
{
	struct callback_state *cb = arg;

	cb->result = res ? res->result : DMA_TRANS_ABORTED;
	complete(&cb->done);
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
		pr_err("ASR_P3004_TRACE %s DT_FAIL root=%pOF compatible_count=%d zynq=%d\n", run_id,
		       root, root ? of_property_count_strings(root, "compatible") : -1,
		       root ? of_device_is_compatible(root, "xlnx,zynq-7000") : 0);
		goto out_root;
	}
	n = of_find_compatible_node(NULL, NULL, "asr,navigator-staging-v1");
	if (!n) {
		pr_err("ASR_P3004_TRACE %s DT_FAIL missing_consumer\n", run_id);
		goto out_root;
	}
	other = of_find_compatible_node(of_node_get(n), NULL, "asr,navigator-staging-v1");
	if (other) {
		pr_err("ASR_P3004_TRACE %s DT_FAIL duplicate_consumer=%pOF\n", run_id, other);
		of_node_put(other);
		goto out_n;
	}
	if (of_parse_phandle_with_args(n, "dmas", "#dma-cells", 0, &a)) {
		pr_err("ASR_P3004_TRACE %s DT_FAIL tx_phandle\n", run_id);
		goto out_n;
	}
	if (of_parse_phandle_with_args(n, "dmas", "#dma-cells", 1, &b)) {
		pr_err("ASR_P3004_TRACE %s DT_FAIL rx_phandle\n", run_id);
		goto out_a;
	}
	{
		struct resource trace_r = { };
		u32 aw = 0, lw = 0;
		int ar = of_address_to_resource(a.np, 0, &trace_r);
		int av = of_property_read_u32(a.np, "xlnx,addrwidth", &aw);
		int lv = of_property_read_u32(a.np, "xlnx,sg-length-width", &lw);

		pr_info("ASR_P3004_TRACE %s DT consumer=%pOF tx=%pOF/%d/%u rx=%pOF/%d/%u names=%d,%d compatible=%d resource_ret=%d start=%pa end=%pa addrwidth=%d/%u lengthwidth=%d/%u sg=%d\n",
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
		pr_err("ASR_P3004_TRACE %s DT_FAIL provider_properties\n", run_id);
		goto out_b;
	}
	for_each_available_child_of_node(a.np, ch) {
		u32 width = 0;
		int wr = of_property_read_u32(ch, "xlnx,datawidth", &width);

		pr_info("ASR_P3004_TRACE %s DT child=%pOF tx=%d rx=%d width=%d/%u dre=%d\n",
			run_id, ch, of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel"),
			of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel"), wr, width,
			of_property_read_bool(ch, "xlnx,include-dre"));
		if ((!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel") &&
		     !of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel")) ||
		    of_property_read_u32(ch, "xlnx,datawidth", &val) || val != 64 ||
		    of_property_read_bool(ch, "xlnx,include-dre")) {
			pr_err("ASR_P3004_TRACE %s DT_FAIL child_properties\n", run_id);
			of_node_put(ch);
			goto out_b;
		}
		tx_channels += !!of_device_is_compatible(ch, "xlnx,axi-dma-mm2s-channel");
		rx_channels += !!of_device_is_compatible(ch, "xlnx,axi-dma-s2mm-channel");
		channels++;
	}
	if (channels != 2 || tx_channels != 1 || rx_channels != 1) {
		pr_err("ASR_P3004_TRACE %s DT_FAIL channel_counts=%d/%d/%d\n", run_id, channels, tx_channels, rx_channels);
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

	pr_info("ASR_P3004_TRACE %s READY tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x\n",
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
	pr_info("ASR_P3004_TRACE %s STOP tx_cr=%08x tx_sr=%08x rx_cr=%08x rx_sr=%08x terminate_tx=%d terminate_rx=%d\n",
		run_id, tc, ts, rc, rs, t, r);
	return !t && !r && !poll &&
		!(tc & (CR_RUN | CR_RESET)) && !(rc & (CR_RUN | CR_RESET)) &&
		(ts & SR_HALTED) && (rs & SR_HALTED);
}

static u8 pattern(size_t i)
{
	return (u8)((i * 37 + 19) ^ (i >> 3));
}

static int submit(struct dma_chan *chan, dma_addr_t addr, size_t len,
		  enum dma_transfer_direction dir, struct callback_state *cb)
{
	struct dma_async_tx_descriptor *desc;
	dma_cookie_t cookie;

	init_completion(&cb->done);
	cb->result = DMA_TRANS_ABORTED;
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

static int roundtrip(size_t len, bool missing, bool retry)
{
	size_t i, cap = ALIGN(len + 32, 8);
	u32 cr, sr, addr, btt, actual = 0;
	bool armed = false, tx = false, rx = false, guards = true;
	int ret;

	memset(p.txbuf, 0xa5, BUF_SIZE);
	memset(p.rxbuf, 0xa5, BUF_SIZE);
	for (i = 0; i < len; i++)
		p.txbuf[GUARD + i] = pattern(i);
	ret = submit(p.rx, p.rxdma + GUARD, cap, DMA_DEV_TO_MEM, &p.rxcb);
	if (ret)
		goto stop;
	cr = readl(p.regs + RX_CR); sr = readl(p.regs + RX_SR);
	addr = readl(p.regs + RX_ADDR); btt = readl(p.regs + RX_LEN);
	armed = (cr & CR_RUN) && !(cr & CR_RESET) &&
		!(sr & (SR_HALTED | SR_IDLE | SR_SG | SR_ERRORS)) &&
		addr == lower_32_bits(p.rxdma + GUARD) && btt == cap;
	pr_info("ASR_P3004_TRACE %s ARM cr=%08x sr=%08x addr=%08x btt=%u expected_addr=%08x expected_btt=%zu\n",
		run_id, cr, sr, addr, btt, lower_32_bits(p.rxdma + GUARD), cap);
	if (!armed) {
		ret = -EIO;
		goto stop;
	}
	if (missing) {
		if (wait_for_completion_timeout(&p.rxcb.done, msecs_to_jiffies(MISSING_MS)))
			ret = -EIO;
		else if (readl(p.regs + RX_SR) & (SR_ERRORS | SR_SG | SR_HALTED | SR_IDLE))
			ret = -EIO;
		else
			ret = 0;
		goto stop;
	}
	ret = submit(p.tx, p.txdma + GUARD, len, DMA_MEM_TO_DEV, &p.txcb);
	if (ret)
		goto stop;
	tx = wait_for_completion_timeout(&p.txcb.done, msecs_to_jiffies(TIMEOUT_MS)) &&
		p.txcb.result == DMA_TRANS_NOERROR &&
		dma_async_is_tx_complete(p.tx, p.txcb.cookie, NULL, NULL) == DMA_COMPLETE;
	rx = wait_for_completion_timeout(&p.rxcb.done, msecs_to_jiffies(TIMEOUT_MS)) &&
		p.rxcb.result == DMA_TRANS_NOERROR &&
		dma_async_is_tx_complete(p.rx, p.rxcb.cookie, NULL, NULL) == DMA_COMPLETE;
	cr = readl(p.regs + TX_SR); sr = readl(p.regs + RX_SR);
	actual = readl(p.regs + RX_LEN);
	pr_info("ASR_P3004_TRACE %s COMPLETE tx_sr=%08x rx_sr=%08x rx_length=%u\n", run_id, cr, sr, actual);
	if (!tx || !rx || !(cr & SR_IDLE) || !(sr & SR_IDLE) ||
	    (cr & (SR_ERRORS | SR_SG | SR_HALTED)) ||
	    (sr & (SR_ERRORS | SR_SG | SR_HALTED)) || actual != len)
		ret = -EIO;
	/* Coherent memory remains owned by DMA until both callbacks and idle. */
	if (!ret) {
		dma_rmb();
		for (i = 0; i < BUF_SIZE; i++) {
			u8 expected_tx = i >= GUARD && i < GUARD + len ? pattern(i - GUARD) : 0xa5;
			u8 expected_rx = i >= GUARD && i < GUARD + len ? pattern(i - GUARD) : 0xa5;

			if (p.txbuf[i] != expected_tx || p.rxbuf[i] != expected_rx) {
				guards = false;
				ret = -EIO;
				break;
			}
		}
	}
stop:
	if (missing || ret) {
		if (!stop_and_prove()) {
			p.quarantine = true;
			return -EBUSY;
		}
		if (missing) {
			dma_rmb();
			if (completion_done(&p.rxcb.done))
				ret = -EIO;
			for (i = 0; i < BUF_SIZE; i++) {
				u8 expected = i >= GUARD && i < GUARD + len ? pattern(i - GUARD) : 0xa5;

				if (p.txbuf[i] != expected || p.rxbuf[i] != 0xa5)
					ret = -EIO;
			}
		}
	} else {
		dmaengine_synchronize(p.tx);
		dmaengine_synchronize(p.rx);
	}
	if (missing)
		pr_info("ASR_P3004 %s TIMEOUT rx_armed=%d tx_issued=0 halted=1 pass=%d\n", run_id, armed, !ret);
	else
		pr_info("ASR_P3004 %s %s bytes=%zu actual=%u armed=%d tx=%d rx=%d guards=%d pass=%d\n",
			run_id, retry ? "RETRY" : "CASE", len, actual, armed, tx, rx, guards, !ret);
	return ret;
}

static void cleanup(void)
{
	if (p.rxbuf)
		dma_free_coherent(p.dma_dev, BUF_SIZE, p.rxbuf, p.rxdma);
	if (p.txbuf)
		dma_free_coherent(p.dma_dev, BUF_SIZE, p.txbuf, p.txdma);
	if (p.regs)
		iounmap(p.regs);
	if (p.rx)
		dma_release_channel(p.rx);
	if (p.tx)
		dma_release_channel(p.tx);
	if (p.dma_dev)
		put_device(p.dma_dev);
	if (p.consumer)
		put_device(&p.consumer->dev);
}

static int __init loopback_init(void)
{
	struct device_node *node = NULL;
	struct device *txdev, *rxdev;
	struct of_phandle_args provider;
	static const size_t sizes[] = { 8, 13, 256, 4096 };
	size_t i;
	int ret;

	if (!enable || !valid_id(run_id))
		return -EINVAL;
	if (strcmp(utsname()->release, "6.12.40-xilinx-g31626ef92ff1")) {
		ret = -ENODEV;
		goto fail;
	}
	ret = validate_dt(&node);
	if (ret)
		goto fail;
	p.consumer = of_find_device_by_node(node);
	of_node_put(node);
	if (!p.consumer) {
		ret = -ENODEV;
		goto fail;
	}
	device_lock(&p.consumer->dev);
	if (p.consumer->dev.driver) {
		ret = -EBUSY;
		goto unlock;
	}
	p.tx = dma_request_chan(&p.consumer->dev, "mm2s");
	if (IS_ERR(p.tx)) {
		ret = PTR_ERR(p.tx); p.tx = NULL;
		goto unlock;
	}
	p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
	if (IS_ERR(p.rx)) {
		ret = PTR_ERR(p.rx); p.rx = NULL;
		goto unlock;
	}
	txdev = dmaengine_get_dma_device(p.tx);
	rxdev = dmaengine_get_dma_device(p.rx);
	if (!txdev || txdev != rxdev || !txdev->of_node ||
	    !of_device_is_compatible(txdev->of_node, "xlnx,axi-dma-1.00.a") ||
	    !of_node_name_eq(txdev->of_node, "dma")) {
		ret = -ENODEV;
		goto unlock;
	}
	if (!txdev->driver || strcmp(txdev->driver->name, "xilinx-vdma")) {
		ret = -ENODEV;
		goto unlock;
	}
	if (of_parse_phandle_with_args(p.consumer->dev.of_node, "dmas",
				       "#dma-cells", 0, &provider)) {
		ret = -ENODEV;
		goto unlock;
	}
	if (provider.np != txdev->of_node)
		ret = -ENODEV;
	else
		ret = 0;
	of_node_put(provider.np);
	if (ret)
		goto unlock;
	p.dma_dev = get_device(txdev);
	p.regs = ioremap(BASE, SIZE);
	if (!p.regs) {
		ret = -ENOMEM;
		goto unlock;
	}
	p.txbuf = dma_alloc_coherent(p.dma_dev, BUF_SIZE, &p.txdma, GFP_KERNEL);
	p.rxbuf = dma_alloc_coherent(p.dma_dev, BUF_SIZE, &p.rxdma, GFP_KERNEL);
	if (!p.txbuf || !p.rxbuf) {
		ret = -ENOMEM;
		goto unlock;
	}
	if (upper_32_bits((u64)p.txdma + BUF_SIZE - 1) || upper_32_bits((u64)p.rxdma + BUF_SIZE - 1) ||
	    !IS_ALIGNED(p.txdma + GUARD, 8) || !IS_ALIGNED(p.rxdma + GUARD, 8)) {
		ret = -ERANGE;
		goto unlock;
	}
	if (!ready_to_start()) {
		ret = -EIO;
		goto unlock;
	}
	__module_get(THIS_MODULE);
	p.pinned = true;
	for (i = 0; i < ARRAY_SIZE(sizes); i++) {
		ret = roundtrip(sizes[i], false, false);
		if (ret)
			goto unlock;
	}
	ret = roundtrip(256, true, false);
	if (!ret) {
		/* The provider resets the whole core per terminate: reallocating
		 * both channel resources restores each channel's IRQ enable. */
		dma_release_channel(p.rx); p.rx = NULL;
		dma_release_channel(p.tx); p.tx = NULL;
		p.tx = dma_request_chan(&p.consumer->dev, "mm2s");
		if (IS_ERR(p.tx)) {
			ret = PTR_ERR(p.tx); p.tx = NULL;
			goto unlock;
		}
		p.rx = dma_request_chan(&p.consumer->dev, "s2mm");
		if (IS_ERR(p.rx)) {
			ret = PTR_ERR(p.rx); p.rx = NULL;
			goto unlock;
		}
		if (dmaengine_get_dma_device(p.tx) != p.dma_dev ||
		    dmaengine_get_dma_device(p.rx) != p.dma_dev ||
		    !ready_to_start()) {
			ret = -EIO;
			goto unlock;
		}
		ret = roundtrip(256, false, true);
		if (!ret && !stop_and_prove()) {
			p.quarantine = true;
			ret = -EBUSY;
		}
	}
unlock:
	device_unlock(&p.consumer->dev);
fail:
	result = ret;
	if (p.quarantine) {
		pr_err("ASR_P3004 %s QUARANTINE result=%d resources retained; stop unproven\n", run_id, ret);
		return 0;
	}
	cleanup();
	if (p.pinned)
		module_put(THIS_MODULE);
	memset(&p, 0, sizeof(p));
	if (ret)
		pr_err("ASR_P3004 %s FAIL result=%d\n", run_id, ret);
	else
		pr_info("ASR_P3004 %s PASS\n", run_id);
	return 0;
}
static void __exit loopback_exit(void) { }
module_init(loopback_init);
module_exit(loopback_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("P3-004 isolated DMAEngine loopback transport probe");



