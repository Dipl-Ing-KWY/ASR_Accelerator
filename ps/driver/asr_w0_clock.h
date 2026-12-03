/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_W0_CLOCK_H
#define ASR_W0_CLOCK_H

/* Freestanding predicate shared by the kernel probe and host regression. */
typedef unsigned int asr_w0_u32;
typedef unsigned long long asr_w0_u64;

#define ASR_W0_FCLK0_CTRL_MASK 0x03f03f30u
#define ASR_W0_FCLK0_CTRL_VALUE 0x00300600u
#define ASR_W0_FCLK0_GATE_CLOSED 0x00000001u
#define ASR_W0_IOPLL_FDIV_SHIFT 12u
#define ASR_W0_IOPLL_FDIV_MASK 0x7fu
#define ASR_W0_IOPLL_BYPASS_QUAL 0x8u
#define ASR_W0_IOPLL_BYPASS_FORCE 0x10u
#define ASR_W0_IOPLL_PWRDOWN 0x2u
#define ASR_W0_IOPLL_RESET 0x1u
#define ASR_W0_BOOT_MODE_IOPLL_BYPASS 0x10u
#define ASR_W0_IOPLL_LOCK 0x4u

struct asr_w0_clock_snapshot {
	asr_w0_u32 fclk0_ctrl;
	asr_w0_u32 fclk0_gate;
	asr_w0_u32 iopll_ctrl;
	asr_w0_u32 boot_mode;
	asr_w0_u32 pll_status;
	asr_w0_u32 ps_hz;
	asr_w0_u64 ccf_hz;
	int ccf_enabled;
};

/* Returns a register-derived nominal rate only for the pinned W0 state. */
static inline asr_w0_u32
asr_w0_clock_nominal_hz(const struct asr_w0_clock_snapshot *s)
{
	asr_w0_u32 feedback_divider, divider0, divider1, hz;
	int effective_bypass;

	if (!s || s->ps_hz != 33333333u || !s->ccf_enabled ||
	    (s->fclk0_ctrl & ASR_W0_FCLK0_CTRL_MASK) != ASR_W0_FCLK0_CTRL_VALUE ||
	    (s->fclk0_gate & ASR_W0_FCLK0_GATE_CLOSED) ||
	    !(s->pll_status & ASR_W0_IOPLL_LOCK) ||
	    (s->iopll_ctrl & (ASR_W0_IOPLL_RESET | ASR_W0_IOPLL_PWRDOWN)))
		return 0;

	/* With QUAL set, the sampled BOOT_MODE strap selects bypass unless FORCE. */
	effective_bypass = !!(s->iopll_ctrl & ASR_W0_IOPLL_BYPASS_FORCE) ||
		(!!(s->iopll_ctrl & ASR_W0_IOPLL_BYPASS_QUAL) &&
		 !!(s->boot_mode & ASR_W0_BOOT_MODE_IOPLL_BYPASS));
	if (effective_bypass)
		return 0;

	feedback_divider = (s->iopll_ctrl >> ASR_W0_IOPLL_FDIV_SHIFT) &
		ASR_W0_IOPLL_FDIV_MASK;
	divider0 = (s->fclk0_ctrl >> 8) & 0x3fu;
	divider1 = (s->fclk0_ctrl >> 20) & 0x3fu;
	if (feedback_divider != 54u || divider0 != 6u || divider1 != 3u)
		return 0;

	/* This bounded product fits u32; these are integer nominal-rate semantics. */
	hz = s->ps_hz * feedback_divider / divider0 / divider1;
	/* CCF must report the same integer-derived nominal rate for this profile. */
	if (hz != 99999999u || s->ccf_hz != hz)
		return 0;
	return (asr_w0_u32)hz;
}

#endif
