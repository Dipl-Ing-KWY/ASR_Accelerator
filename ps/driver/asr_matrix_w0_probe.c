// SPDX-License-Identifier: GPL-2.0
/* Isolated review build. No START, cdev, userspace mapping or DMA allocation. */
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/irq.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_irq.h>
#include <linux/platform_device.h>
#include <linux/sizes.h>
#include "asr_matrix_w0_review.h"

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

/* FSBL owns rate programming. Observe the established CCF state before MMIO. */
static int asr_w0_check_clock(void)
{
	struct of_phandle_args spec = { .args_count = 1, .args = { 15 } };
	struct clk *clk;
	unsigned long hz;
	bool running;

	spec.np = of_find_compatible_node(NULL, NULL, "xlnx,ps7-clkc");
	if (!spec.np)
		return -ENODEV;
	clk = of_clk_get_from_provider(&spec);
	of_node_put(spec.np);
	if (IS_ERR_OR_NULL(clk))
		return clk ? PTR_ERR(clk) : -ENODEV;
	hz = clk_get_rate(clk);
	running = __clk_is_enabled(clk);
	clk_put(clk);
	return running && (hz == 99999999 || hz == 100000000) ? 0 : -ERANGE;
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
	if (!asr_w0_identity_ok(readl(regs), readl(regs + 4),
				readl(regs + 8), readl(regs + 12)))
		return -ENODEV;
	if (readl(regs + 20) || readl(regs + 24) ||
	    readl(regs + 72) || readl(regs + 76))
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
