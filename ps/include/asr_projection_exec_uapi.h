/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
#ifndef ASR_PROJECTION_EXEC_UAPI_H
#define ASR_PROJECTION_EXEC_UAPI_H

#include <linux/ioctl.h>
#include <linux/types.h>

#define ASR_PROJECTION_EXEC_PROJECTION_OUT 1u
#define ASR_PROJECTION_EXEC_PROJECTION_FFN3 2u
/* Keep the native Conv1 band distinct from the established FFN3_NEXT ID 3. */
#define ASR_PROJECTION_EXEC_PROJECTION_CONV1 174u
#define ASR_PROJECTION_EXEC_OUT ASR_PROJECTION_EXEC_PROJECTION_OUT
#define ASR_PROJECTION_EXEC_FFN3 ASR_PROJECTION_EXEC_PROJECTION_FFN3
#define ASR_PROJECTION_EXEC_CONV1 ASR_PROJECTION_EXEC_PROJECTION_CONV1
#define ASR_PROJECTION_EXEC_WORK_COUNT 96u
#define ASR_PROJECTION_EXEC_TILE_BYTES 256u
#define ASR_PROJECTION_EXEC_RX_BYTES \
	(ASR_PROJECTION_EXEC_WORK_COUNT * ASR_PROJECTION_EXEC_TILE_BYTES)

/* Test-only fixed Conv1 batch for the frozen 16x16 candidate profile. */
#define ASR_PROJECTION_EXEC_CONV1_BATCH_BANDS 38u
#define ASR_PROJECTION_EXEC_CONV1_BATCH_WORKS 912u
#define ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES 3742848u
#define ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES 933888u

/* tx_ptr/rx_ptr are userspace virtual addresses; never DMA addresses. */
struct asr_projection_exec_request {
	__u64 tx_ptr;
	__u64 rx_ptr;
	__u32 projection;
	__u32 tx_bytes;
	__u32 rx_bytes;
	__u32 completed_works;
	__u64 job_id;
};

struct asr_projection_exec_conv1_batch_request {
	struct asr_projection_exec_request run;
	/* Userspace one-byte atomic 0/1 cancellation flag. */
	__u64 cancel_ptr;
};

/* BTT19 fixed OUT/FFN3. TX is compact; successful RX contains both M panels. */
struct asr_projection_exec_u3_request {
	struct asr_projection_exec_request run;
	/* Userspace one-byte atomic 0/1 cancellation flag. */
	__u64 cancel_ptr;
};

#define ASR_PROJECTION_EXEC_RUN \
	_IOWR('P', 0x20, struct asr_projection_exec_request)
#define ASR_PROJECTION_EXEC_CONV1_BATCH \
	_IOWR('P', 0x21, struct asr_projection_exec_conv1_batch_request)
#define ASR_PROJECTION_EXEC_U3_RUN \
	_IOWR('P', 0x22, struct asr_projection_exec_u3_request)

#endif /* ASR_PROJECTION_EXEC_UAPI_H */
