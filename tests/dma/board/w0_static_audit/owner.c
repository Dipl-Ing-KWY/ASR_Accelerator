// SPDX-License-Identifier: GPL-2.0
/* Boot-lifetime software resource reservations only. No PL bus transactions. */
#include <linux/init.h>
#include <linux/interrupt.h>
#include <linux/ioport.h>
#include <linux/irq.h>
#include <linux/sizes.h>
#include <linux/string.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>

#if defined(MODULE) || IS_ENABLED(CONFIG_MODULES) || IS_ENABLED(CONFIG_OF_OVERLAY) || IS_ENABLED(CONFIG_FPGA_MGR_ZYNQ_FPGA) || IS_ENABLED(CONFIG_DEVMEM)
#error "Use the dedicated static audit configuration"
#endif
static irqreturn_t audit_disabled(int irq, void *arg)
{
	return IRQ_NONE;
}

static int __init w0_static_audit(void)
{
	struct device_node *np;
	struct of_phandle_args s;
	struct resource r;
	const char *status;
	int irq, ret = -EINVAL;

	np = of_find_node_by_path("/matrix@43c40000");
	if (!np)
		return -ENODEV;
	if (of_property_read_string(np, "status", &status) || strcmp(status, "disabled") ||
	    !of_device_is_compatible(np, "asr,matrix-job-v1") ||
	    of_address_to_resource(np, 0, &r) || r.start != 0x43c40000 ||
	    resource_size(&r) != SZ_64K || of_irq_parse_one(np, 0, &s))
		goto done;
	if (s.args_count != 3 || s.args[0] || s.args[1] != 31 ||
	    s.args[2] != IRQ_TYPE_LEVEL_HIGH ||
	    !(of_device_is_compatible(s.np, "arm,cortex-a9-gic") ||
	      of_device_is_compatible(s.np, "arm,pl390"))) {
		of_node_put(s.np);
		goto done;
	}
	of_node_put(s.np);
	irq = of_irq_get(np, 0);
	if (irq <= 0 || irq_get_trigger_type(irq) != IRQ_TYPE_LEVEL_HIGH)
		goto done;
	if (!request_mem_region(r.start, resource_size(&r), "w0-static-audit")) {
		ret = -EBUSY;
		goto done;
	}
	ret = request_irq(irq, audit_disabled, IRQF_NO_AUTOEN, "w0-static-audit", np);
	if (ret)
		release_mem_region(r.start, resource_size(&r));
	else
		pr_info("W0_RESOURCE_AUDIT window=%pa irq=%d disabled; no PL access\n", &r.start, irq);
done:
	of_node_put(np);
	if (ret)
		pr_err("W0_RESOURCE_AUDIT blocked: %d\n", ret);
	return ret;
}
late_initcall(w0_static_audit);
