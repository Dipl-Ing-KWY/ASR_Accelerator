// SPDX-License-Identifier: GPL-2.0
/* Read-only PS clock witness for the disabled-node static audit kernel. */
#include <linux/init.h>
#include <linux/errno.h>
#include <linux/printk.h>
#include "asr_w0_clock_linux.h"

#if defined(MODULE) || IS_ENABLED(CONFIG_MODULES) || IS_ENABLED(CONFIG_DEVMEM)
#error "Use the dedicated static audit configuration"
#endif

static int __init w0_static_clock_audit(void)
{
	struct asr_w0_clock_snapshot snapshot = { 0 };
	int ret;
	asr_w0_u32 nominal_hz;

	ret = asr_w0_capture_clock(&snapshot);
	if (ret)
		goto report;
	nominal_hz = asr_w0_clock_nominal_hz(&snapshot);
	pr_info("W0_CLOCK_AUDIT ctrl=%08x pll=%08x lock=%08x gate=%08x boot_mode=%08x ps_hz=%u nominal_hz=%u ccf_hz=%llu enabled=%d\n",
		snapshot.fclk0_ctrl, snapshot.iopll_ctrl, snapshot.pll_status,
		snapshot.fclk0_gate, snapshot.boot_mode, snapshot.ps_hz,
		nominal_hz, snapshot.ccf_hz, snapshot.ccf_enabled);
	ret = nominal_hz ? 0 : -ERANGE;
report:
	if (ret)
		pr_err("W0_CLOCK_AUDIT blocked: %d\n", ret);
	return ret;
}
late_initcall(w0_static_clock_audit);
