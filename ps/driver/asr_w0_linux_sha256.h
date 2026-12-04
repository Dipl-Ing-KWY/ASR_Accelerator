/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_W0_LINUX_SHA256_H
#define ASR_W0_LINUX_SHA256_H
#include <linux/types.h>

void asr_w0_linux_sha256(const unsigned char *data, unsigned int bytes,
			 unsigned char digest[32]);
#endif
