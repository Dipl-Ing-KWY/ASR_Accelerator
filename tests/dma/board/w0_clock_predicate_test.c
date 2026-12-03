/* SPDX-License-Identifier: GPL-2.0 */
/* Independent host oracle for the production W0 clock classifier. */
#include <stdio.h>
#include "asr_w0_clock.h"

static int expect_nominal(const char *name,
		const struct asr_w0_clock_snapshot *snapshot, asr_w0_u32 expected)
{
	asr_w0_u32 actual = asr_w0_clock_nominal_hz(snapshot);

	if (actual != expected) {
		fprintf(stderr, "%s: nominal=%u expected=%u\n", name, actual, expected);
		return 1;
	}
	printf("PASS %s nominal=%u\n", name, actual);
	return 0;
}

int main(void)
{
	/* Exact read-only Linux late-init witness supplied for this task. */
	struct asr_w0_clock_snapshot base = {
		.fclk0_ctrl = 0x00300600u,
		.fclk0_gate = 0x00000000u,
		.iopll_ctrl = 0x00036000u,
		.boot_mode = 0x00000000u,
		.pll_status = 0x0000003fu,
		.ps_hz = 33333333u,
		.ccf_hz = 99999999u,
		.ccf_enabled = 1,
	};
	struct asr_w0_clock_snapshot test;
	int failures = 0;

	failures += expect_nominal("Linux late-init witness", &base, 99999999u);
	test = base;
	test.iopll_ctrl = 0x00036008u;
	failures += expect_nominal("qualified mode with strap clear", &test, 99999999u);

	/* Same derived/CCF rate does not excuse a different source or divider. */
	test = base;
	test.fclk0_ctrl = 0x00300620u;
	failures += expect_nominal("wrong source with same CCF rate", &test, 0u);
	test = base;
	test.fclk0_ctrl = 0x00300610u;
	failures += expect_nominal("noncanonical source encoding 1", &test, 0u);
	test = base;
	test.fclk0_ctrl = 0x00101200u;
	failures += expect_nominal("wrong dividers with same CCF rate", &test, 0u);
	test = base;
	test.fclk0_ctrl = 0x00600600u;
	failures += expect_nominal("restored SD 50 MHz dividers", &test, 0u);

	/* QUAL selects the sampled strap. FORCE overrides it and always bypasses. */
	test = base;
	test.iopll_ctrl = 0x00036008u;
	test.boot_mode = 0x00000010u;
	failures += expect_nominal("effective bypass from latched strap", &test, 0u);
	test = base;
	test.iopll_ctrl |= 0x00000010u;
	failures += expect_nominal("forced PLL bypass", &test, 0u);
	test = base;
	test.iopll_ctrl = 0x00036000u;
	test.boot_mode = 0x00000010u;
	failures += expect_nominal("QUAL clear uses FORCE bit", &test, 99999999u);

	test = base;
	test.pll_status &= ~0x00000004u;
	failures += expect_nominal("unlocked IO PLL", &test, 0u);
	test = base;
	test.fclk0_gate = 0x00000001u;
	failures += expect_nominal("closed FCLK0 gate", &test, 0u);
	test = base;
	test.iopll_ctrl |= 0x00000001u;
	failures += expect_nominal("IO PLL held in reset", &test, 0u);
	test = base;
	test.iopll_ctrl |= 0x00000002u;
	failures += expect_nominal("IO PLL powered down", &test, 0u);
	test = base;
	test.iopll_ctrl = 0x00035008u;
	failures += expect_nominal("wrong IO PLL feedback divider", &test, 0u);
	test = base;
	test.ps_hz = 33333334u;
	test.ccf_hz = 100000000u;
	failures += expect_nominal("wrong PS reference", &test, 0u);
	test = base;
	test.ccf_enabled = 0;
	failures += expect_nominal("CCF clock disabled", &test, 0u);
	test = base;
	test.ccf_hz = 100000000u;
	failures += expect_nominal("CCF and register-derived rates disagree", &test, 0u);

	return failures ? 1 : 0;
}
