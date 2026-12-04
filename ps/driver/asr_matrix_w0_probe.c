// SPDX-License-Identifier: GPL-2.0
/* Isolated review build. No START, cdev, userspace mapping or DMA allocation. */
#include <linux/clk.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/irq.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_irq.h>
#include <linux/platform_device.h>
#include <linux/sizes.h>
#include "asr_w0_clock_linux.h"
#include "asr_matrix_w0_review.h"
#include "asr_matrix_w0_regmap.h"

static irqreturn_t asr_w0_disabled_irq(int irq, void *data)
{
	return IRQ_NONE;
}

/* Reject another enabled DT consumer even when its driver has not bound. */
static bool asr_w0_spi_conflicts(struct device_node *self, struct device_node *gic,
				 const char *property)
{
	struct device_node *node = NULL;
	struct of_phandle_args spec;
	int i;

	while ((node = of_find_node_with_property(node, property))) {
		if (node == self || !of_device_is_available(node))
			continue;
		for (i = 0; !of_irq_parse_one(node, i, &spec); ++i) {
			bool conflict = spec.np == gic && spec.args_count == 3 &&
					spec.args[0] == 0 && spec.args[1] == 31;
			of_node_put(spec.np);
			if (conflict) {
				of_node_put(node);
				return true;
			}
		}
	}
	return false;
}

/* FSBL owns rate programming. Compare the live SLCR snapshot with CCF state. */
static int asr_w0_check_clock(void)
{
	struct asr_w0_clock_snapshot snapshot = { 0 };
	asr_w0_u32 nominal_hz;
	int ret = asr_w0_capture_clock(&snapshot);

	if (ret)
		return ret;
	nominal_hz = asr_w0_clock_nominal_hz(&snapshot);
	pr_info("W0_CLOCK ctrl=%08x pll=%08x lock=%08x gate=%08x boot_mode=%08x ps_hz=%u nominal_hz=%u ccf_hz=%llu enabled=%d\n",
		snapshot.fclk0_ctrl, snapshot.iopll_ctrl, snapshot.pll_status,
		snapshot.fclk0_gate, snapshot.boot_mode, snapshot.ps_hz,
		nominal_hz, snapshot.ccf_hz, snapshot.ccf_enabled);
	return nominal_hz ? 0 : -ERANGE;
}

static int asr_w0_probe(struct platform_device *pdev)
{
	struct resource *res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	struct of_phandle_args spec;
	void __iomem *regs;
	int irq, err, len;
	bool spi_ok;

	if (!res || res->start != 0x43c40000 || resource_size(res) != SZ_64K)
		return -EINVAL;
	err = of_irq_parse_one(pdev->dev.of_node, 0, &spec);
	if (err)
		return err;
	spi_ok = (of_device_is_compatible(spec.np, "arm,cortex-a9-gic") ||
		  of_device_is_compatible(spec.np, "arm,pl390")) &&
		 spec.args_count == 3 && spec.args[0] == 0 && spec.args[1] == 31 &&
		 spec.args[2] == IRQ_TYPE_LEVEL_HIGH &&
		 !asr_w0_spi_conflicts(pdev->dev.of_node, spec.np, "interrupts") &&
		 !asr_w0_spi_conflicts(pdev->dev.of_node, spec.np, "interrupts-extended");
	of_node_put(spec.np);
	if (!spi_ok || of_find_property(pdev->dev.of_node, "interrupts-extended", NULL) ||
	    !of_find_property(pdev->dev.of_node, "interrupts", &len) || len != 3 * sizeof(__be32))
		return -EINVAL;
	irq = platform_get_irq(pdev, 0);
	if (irq < 0)
		return irq;
	if (irq_get_trigger_type(irq) != IRQ_TYPE_LEVEL_HIGH)
		return -EINVAL;
	err = asr_w0_check_clock();
	if (err)
		return err;
	regs = devm_ioremap_resource(&pdev->dev, res);
	if (IS_ERR(regs))
		return PTR_ERR(regs);
	if (!asr_w0_identity_ok(readl(regs + ASR_W0_REG_ID),
				readl(regs + ASR_W0_REG_BUILD),
				readl(regs + ASR_W0_REG_CONFIG),
				readl(regs + ASR_W0_REG_ABI)))
		return -ENODEV;
	if (readl(regs + ASR_W0_REG_STATUS) != ASR_W0_STATUS_READY ||
	    readl(regs + ASR_W0_REG_ERROR) ||
	    readl(regs + ASR_W0_REG_RD_PENDING) ||
	    readl(regs + ASR_W0_REG_WR_PENDING))
		return -EBUSY;
	/* Exclusive ownership probe only. The line stays disabled throughout. */
	return devm_request_irq(&pdev->dev, irq, asr_w0_disabled_irq,
				IRQF_NO_AUTOEN, dev_name(&pdev->dev), pdev);
}

static const struct of_device_id asr_w0_matches[] = {
	{ .compatible = "asr,matrix-job-v1" }, {}
};
static struct platform_driver asr_w0_driver = {
	.probe = asr_w0_probe,
	.driver = { .name = "asr-matrix-w0-review", .of_match_table = asr_w0_matches },
};
module_platform_driver(asr_w0_driver);
MODULE_DESCRIPTION("Navigator W0 read-only identity and resource probe");
MODULE_LICENSE("GPL");
