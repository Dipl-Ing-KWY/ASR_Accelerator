/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
#ifndef ASR_W0_FFN3_UAPI_H
#define ASR_W0_FFN3_UAPI_H

#include "asr_matrix_job_v1.h"

#define ASR_W0_FFN3_DEVICE "/dev/asr-w0-ffn3"
#define ASR_W0_FFN3_CONTRACT 1u
#define ASR_W0_FFN3_A_HANDLE 1u
#define ASR_W0_FFN3_B_HANDLE 2u
#define ASR_W0_FFN3_C_HANDLE 3u
#define ASR_W0_FFN3_A_SIZE 20480u
#define ASR_W0_FFN3_B_SIZE 122880u
#define ASR_W0_FFN3_C_SIZE 24576u

/* These bits describe the measured state and guarantees of this session. */
#define ASR_W0_CAP_EXCLUSIVE_IRQ (1u << 0)
#define ASR_W0_CAP_IDLE         (1u << 1)
#define ASR_W0_CAP_IRQ_DISABLED (1u << 2)
#define ASR_W0_CAP_PERMANENT    (1u << 3)
#define ASR_W0_CAP_NO_MMAP      (1u << 4)
#define ASR_W0_CAP_NO_CLOSE_FREE (1u << 5)
#define ASR_W0_CAP_NO_UNBIND    (1u << 6)
#define ASR_W0_CAP_FIXED_POOL   (1u << 7)

struct asr_w0_ffn3_caps_v1 {
	__u32 version, flags, id, build, config, abi;
	__u32 fclk0_ctrl, fclk0_gate, iopll_ctrl, boot_mode, pll_status;
	__u32 ps_hz, ccf_hz_lo, ccf_hz_hi, ccf_enabled;
};

struct asr_w0_ffn3_handles_v1 {
	__u32 a, b, c;
};

#define ASR_W0_DONE_IRQ_QUIESCED (1u << 0)
#define ASR_W0_DONE_CPU_ACQUIRED (1u << 1)

struct asr_w0_ffn3_completion_v1 {
	struct asr_matrix_job_v1 descriptor;
	__u32 generation_lo, generation_hi, status, error, node;
	__u32 rd_bytes, wr_bytes, rd_pending, wr_pending, flags;
};

/* The single session writes exact whole B (once), then whole A per job.
 * read() copies one retired C and consumes that generation on success.
 * All ioctl payloads have identical layout on 32- and 64-bit userspace. */
#define ASR_W0_FFN3_QUERY _IOR('P', 0x31, struct asr_w0_ffn3_caps_v1)
#define ASR_W0_FFN3_ALLOC _IOR('P', 0x32, struct asr_w0_ffn3_handles_v1)
#define ASR_W0_FFN3_DISCARD_A _IO('P', 0x33)
#define ASR_W0_FFN3_COMPLETION _IOR('P', 0x34, struct asr_w0_ffn3_completion_v1)
#define ASR_W0_FFN3_QUARANTINE _IO('P', 0x35)

#endif
