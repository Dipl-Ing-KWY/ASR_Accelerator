/* SPDX-License-Identifier: GPL-2.0 */
/* HOST-only tests for the real Linux W0 session admission helpers and digest. */
#include "../../../..//ps/driver/asr_w0_ffn3_session.h"
#include "../../../..//ps/driver/asr_w0_linux_sha256.h"
#include "../../../..//ps/include/asr_w0_ffn3_uapi.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

_Static_assert(sizeof(struct asr_matrix_job_v1) == 32, "submit ABI size");
_Static_assert(ASR_MATRIX_SUBMIT_V1 == 0x40205030u, "submit ioctl value");
_Static_assert(sizeof(struct asr_w0_ffn3_caps_v1) == 60, "caps ABI size");
_Static_assert(sizeof(struct asr_w0_ffn3_handles_v1) == 12, "handles ABI size");
_Static_assert(sizeof(struct asr_w0_ffn3_completion_v1) == 72, "completion ABI size");

static unsigned int checks;

static void check(int ok, const char *label)
{
	++checks;
	if (!ok) {
		fprintf(stderr, "FAIL W0 Linux session HOST: %s\n", label);
		exit(1);
	}
}

static void lifecycle(void)
{
	struct asr_w0_ffn3_session_state s = { 0 };

	check(asr_w0_ffn3_can_open(&s), "pristine owner permits first open");
	check(!asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_B_SIZE),
	      "pristine session cannot write before handles");
	check(!asr_w0_ffn3_can_submit(&s), "pristine session cannot submit");
	check(!asr_w0_ffn3_can_read(&s, 1, 1, ASR_W0_FFN3_C_SIZE),
	      "pristine session cannot read C");

	s.opened = 1;
	check(!asr_w0_ffn3_can_open(&s), "no concurrent second open");
	check(!asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_B_SIZE),
	      "open without issued handles cannot write");
	s.handles_issued = 1;
	check(asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_B_SIZE) ==
	      ASR_W0_FFN3_B_HANDLE, "first exact B write targets B");
	check(!asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_B_SIZE - 1),
	      "short B write rejected");
	check(!asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_A_SIZE),
	      "A cannot precede sealed B");

	s.b_sealed = 1;
	check(asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_A_SIZE) ==
	      ASR_W0_FFN3_A_HANDLE, "post-seal exact A write targets A");
	check(!asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_A_SIZE - 1),
	      "short A write rejected");
	s.a_staged = 1;
	check(asr_w0_ffn3_can_submit(&s), "sealed B and staged A permit submit");
	check(!asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_A_SIZE),
	      "duplicate A write rejected while staged");
	check(!asr_w0_ffn3_write_slot(&s, 0, 0, ASR_W0_FFN3_A_SIZE),
	      "write rejected while core is not idle");
	check(!asr_w0_ffn3_write_slot(&s, 1, 1, ASR_W0_FFN3_A_SIZE),
	      "write rejected while C is unread");

	check(asr_w0_ffn3_can_read(&s, 1, 1, ASR_W0_FFN3_C_SIZE),
	      "exact C read requires retired idle generation");
	check(!asr_w0_ffn3_can_read(&s, 0, 1, ASR_W0_FFN3_C_SIZE),
	      "C read rejected before owner idle");
	check(!asr_w0_ffn3_can_read(&s, 1, 0, ASR_W0_FFN3_C_SIZE),
	      "C read rejected without retired C");
	check(!asr_w0_ffn3_can_read(&s, 1, 1, ASR_W0_FFN3_C_SIZE - 1),
	      "short C read rejected");
	check(!asr_w0_ffn3_can_read(&s, 1, 1, ASR_W0_FFN3_C_SIZE + 1),
	      "oversized C read rejected");

	s.offline = 1;
	check(!asr_w0_ffn3_can_submit(&s), "OFFLINE blocks submit");
	check(!asr_w0_ffn3_write_slot(&s, 1, 0, ASR_W0_FFN3_A_SIZE),
	      "OFFLINE blocks staging");
	check(!asr_w0_ffn3_can_read(&s, 1, 1, ASR_W0_FFN3_C_SIZE),
	      "OFFLINE blocks C read");
	s.opened = 0;
	check(!asr_w0_ffn3_can_open(&s), "OFFLINE owner cannot reopen");
	s.offline = 0;
	check(!asr_w0_ffn3_can_open(&s), "issued permanent handles cannot be reopened");
}

static void digest(void)
{
	static const unsigned char expected[32] = {
		0xba,0x78,0x16,0xbf,0x8f,0x01,0xcf,0xea,
		0x41,0x41,0x40,0xde,0x5d,0xae,0x22,0x23,
		0xb0,0x03,0x61,0xa3,0x96,0x17,0x7a,0x9c,
		0xb4,0x10,0xff,0x61,0xf2,0x00,0x15,0xad
	};
	static const char multiblock[] =
		"abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmn"
		"hijklmnoijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu";
	static const unsigned char expected_multiblock[32] = {
		0xcf,0x5b,0x16,0xa7,0x78,0xaf,0x83,0x80,
		0x03,0x6c,0xe5,0x9e,0x7b,0x04,0x92,0x37,
		0x0b,0x24,0x9b,0x11,0xe8,0xf0,0x7a,0x51,
		0xaf,0xac,0x45,0x03,0x7a,0xfe,0xe9,0xd1
	};
	unsigned char result[32];

	asr_w0_linux_sha256((const unsigned char *)"abc", 3, result);
	check(!memcmp(result, expected, sizeof(expected)), "SHA-256 abc golden vector");
	check(sizeof(multiblock) - 1 == 112, "SHA-256 multiblock vector length");
	asr_w0_linux_sha256((const unsigned char *)multiblock,
			    sizeof(multiblock) - 1, result);
	check(!memcmp(result, expected_multiblock, sizeof(expected_multiblock)),
	      "SHA-256 112-byte multiblock golden vector");
}

int main(void)
{
	lifecycle();
	digest();
	printf("PASS W0 Linux session HOST checks=%u lifecycle=1 uapi=1 sha256=1\n", checks);
	return 0;
}
