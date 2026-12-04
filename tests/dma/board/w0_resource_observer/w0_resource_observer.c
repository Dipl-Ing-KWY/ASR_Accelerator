// SPDX-License-Identifier: GPL-2.0
/* One diagnostic snapshot. No W0 mapping, IRQ action, or pool attachment. */
#include <linux/interrupt.h>
#include <linux/irq.h>
#include <linux/module.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
#include <linux/of_reserved_mem.h>

#include "asr_w0_clock_linux.h"

static int __init w0_observe(void)
{
	struct asr_w0_clock_snapshot clock;
	struct device_node *w0, *pool, *reference;
	struct of_phandle_args spec;
	struct reserved_mem *reserved;
	struct resource mmio, memory;
	struct irq_data *irq_data;
	unsigned int irq;
	bool match;
	int ret = -EINVAL;

	w0 = of_find_node_by_path("/matrix@43c40000");
	pool = of_find_node_by_path("/reserved-memory/ffn3@ffc0000");
	if (!w0 || !pool || !of_device_is_available(w0) || !of_device_is_available(pool) ||
	    !of_device_is_compatible(w0, "asr,matrix-job-v1") ||
	    !of_device_is_compatible(pool, "shared-dma-pool") ||
	    !of_property_read_bool(pool, "no-map") || of_property_read_bool(pool, "reusable") ||
	    of_property_read_bool(pool, "linux,cma-default") || of_property_read_bool(pool, "linux,dma-default") ||
	    of_property_match_string(w0, "memory-region-names", "ffn3") != 0 ||
	    of_address_to_resource(w0, 0, &mmio) || mmio.start != 0x43c40000 || mmio.end != 0x43c4ffff ||
	    of_address_to_resource(pool, 0, &memory) || memory.start != 0x0ffc0000 || memory.end != 0x0fffffff)
		goto out;
	reserved = of_reserved_mem_lookup(pool);
	if (!reserved || reserved->base != memory.start || reserved->size != resource_size(&memory))
		goto out;
	reference = of_parse_phandle(w0, "memory-region", 0);
	match = reference == pool;
	of_node_put(reference);
	if (!match || of_irq_parse_one(w0, 0, &spec))
		goto out;
	match = spec.args_count == 3 && spec.args[0] == 0 && spec.args[1] == 31 &&
		spec.args[2] == IRQ_TYPE_LEVEL_HIGH && of_device_is_compatible(spec.np, "arm,cortex-a9-gic");
	of_node_put(spec.np);
	if (!match)
		goto out;
	ret = asr_w0_capture_clock(&clock);
	if (ret)
		goto out;
	ret = -EINVAL;
	if (!asr_w0_clock_nominal_hz(&clock))
		goto out;

	/* Resolve through Linux GIC, like the owner. This may allocate a Linux
	 * IRQ descriptor and set its type. It installs no handler and leaves
	 * the line disabled. The mapping remains for this observation boot. */
	irq = irq_of_parse_and_map(w0, 0);
	irq_data = irq ? irq_get_irq_data(irq) : NULL;
	if (!irq_data || irqd_to_hwirq(irq_data) != 63 || !irqd_irq_disabled(irq_data) ||
	    irq_get_trigger_type(irq) != IRQ_TYPE_LEVEL_HIGH || irq_has_action(irq))
		goto out;
	pr_info("ASR_W0_RESOURCE_ONLY mmio=43c40000-43c4ffff virq=%u hwirq=63 type=4 disabled=1 action=0 pool=0ffc0000-0fffffff nomap_dt=1 ccf_hz=%llu nominal_hz=%u ccf_enabled=%d ctrl=%08x pll=%08x lock=%08x gate=%08x mode=%08x\n",
		irq, clock.ccf_hz, asr_w0_clock_nominal_hz(&clock), clock.ccf_enabled,
		clock.fclk0_ctrl, clock.iopll_ctrl, clock.pll_status, clock.fclk0_gate, clock.boot_mode);
	ret = 0;
out:
	of_node_put(pool);
	of_node_put(w0);
	if (ret)
		pr_err("ASR_W0_RESOURCE_BLOCKED error=%d\n", ret);
	return ret;
}
module_init(w0_observe);
MODULE_DESCRIPTION("ASR W0 non-submitting Linux resource observer");
MODULE_LICENSE("GPL");
