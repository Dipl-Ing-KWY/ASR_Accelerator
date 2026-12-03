/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_W0_CLOCK_LINUX_H
#define ASR_W0_CLOCK_LINUX_H

#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/resource.h>
#include <linux/string.h>
#include "asr_w0_clock.h"

/* Capture only the one available Zynq clock controller under its SLCR owner. */
static inline int asr_w0_capture_clock(struct asr_w0_clock_snapshot *snapshot)
{
	struct device_node *clkc = NULL, *node = NULL, *slcr = NULL;
	struct resource slcr_resource;
	struct of_phandle_args spec = { .args_count = 1, .args = { 15 } };
	void __iomem *base = NULL;
	struct clk *clk;
	int ret = -ENODEV;

	if (!snapshot)
		return -EINVAL;
	memset(snapshot, 0, sizeof(*snapshot));
	for_each_compatible_node(node, NULL, "xlnx,ps7-clkc") {
		if (of_device_is_available(node)) {
			if (clkc) {
				of_node_put(node);
				ret = -EINVAL;
				goto out;
			}
			clkc = of_node_get(node);
		}
	}
	if (!clkc)
		goto out;
	slcr = of_get_parent(clkc);
	if (!slcr || !of_device_is_available(slcr) ||
	    !of_device_is_compatible(slcr, "xlnx,zynq-slcr") ||
	    of_address_to_resource(slcr, 0, &slcr_resource) ||
	    slcr_resource.start != 0xf8000000 || resource_size(&slcr_resource) < 0x260) {
		ret = -EINVAL;
		goto out;
	}
	base = of_iomap(slcr, 0);
	if (!base) {
		ret = -ENOMEM;
		goto out;
	}
	if (of_property_read_u32(clkc, "ps-clk-frequency", &snapshot->ps_hz)) {
		ret = -EINVAL;
		goto out;
	}
	snapshot->iopll_ctrl = readl(base + 0x108);
	snapshot->pll_status = readl(base + 0x10c);
	snapshot->fclk0_ctrl = readl(base + 0x170);
	snapshot->fclk0_gate = readl(base + 0x178);
	snapshot->boot_mode = readl(base + 0x25c);
	spec.np = clkc;
	clk = of_clk_get_from_provider(&spec);
	if (IS_ERR_OR_NULL(clk)) {
		ret = clk ? PTR_ERR(clk) : -ENODEV;
		goto out;
	}
	snapshot->ccf_hz = clk_get_rate(clk);
	snapshot->ccf_enabled = __clk_is_enabled(clk);
	clk_put(clk);
	ret = 0;
out:
	if (base)
		iounmap(base);
	if (slcr)
		of_node_put(slcr);
	if (clkc)
		of_node_put(clkc);
	return ret;
}

#endif
