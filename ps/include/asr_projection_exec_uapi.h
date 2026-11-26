/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
#ifndef ASR_PROJECTION_EXEC_UAPI_H
#define ASR_PROJECTION_EXEC_UAPI_H

#include <linux/ioctl.h>
#include <linux/types.h>

#define ASR_PROJECTION_EXEC_PROJECTION_OUT 1u
#define ASR_PROJECTION_EXEC_PROJECTION_FFN3 2u
#define ASR_PROJECTION_EXEC_OUT ASR_PROJECTION_EXEC_PROJECTION_OUT
#define ASR_PROJECTION_EXEC_FFN3 ASR_PROJECTION_EXEC_PROJECTION_FFN3
#define ASR_PROJECTION_EXEC_WORK_COUNT 96u
#define ASR_PROJECTION_EXEC_TILE_BYTES 256u
#define ASR_PROJECTION_EXEC_RX_BYTES \
	(ASR_PROJECTION_EXEC_WORK_COUNT * ASR_PROJECTION_EXEC_TILE_BYTES)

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

#define ASR_PROJECTION_EXEC_RUN \
	_IOWR('P', 0x20, struct asr_projection_exec_request)

#endif /* ASR_PROJECTION_EXEC_UAPI_H */
