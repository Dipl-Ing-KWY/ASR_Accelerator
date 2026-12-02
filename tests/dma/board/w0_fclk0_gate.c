// SPDX-License-Identifier: GPL-2.0
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/module.h>
#include <linux/of.h>

static struct clk *fclk;
static unsigned long old_rate;

static int __init gate_init(void)
{
	struct of_phandle_args spec = { .args_count = 1, .args = { 15 } };
	int ret;

	spec.np = of_find_compatible_node(NULL, NULL, "xlnx,ps7-clkc");
	if (!spec.np)
		return -ENODEV;
	fclk = of_clk_get_from_provider(&spec);
	of_node_put(spec.np);
	if (IS_ERR_OR_NULL(fclk))
		return fclk ? PTR_ERR(fclk) : -ENOENT;
	old_rate = clk_get_rate(fclk);
	if (old_rate < 49999998 || old_rate > 50000001 || __clk_is_enabled(fclk)) {
		ret = -EBUSY;
		goto put;
	}
	ret = clk_prepare_enable(fclk);
	if (ret)
		goto put;
	if (!__clk_is_enabled(fclk) || clk_get_rate(fclk) != old_rate) {
		clk_disable_unprepare(fclk);
		ret = -EIO;
		goto put;
	}
	pr_info("W0 FCLK0 gate held at %lu Hz\n", old_rate);
	return 0;
put:
	clk_put(fclk);
	return ret;
}

static void __exit gate_exit(void)
{
	clk_disable_unprepare(fclk);
	pr_info("W0 FCLK0 dropped own ref: enabled=%d rate=%lu old=%lu\n",
		__clk_is_enabled(fclk), clk_get_rate(fclk), old_rate);
	clk_put(fclk);
}
module_init(gate_init);
module_exit(gate_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Temporary Navigator FCLK0 gate-only reference");
