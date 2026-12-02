#ifndef ASR_MATRIX_JOB_V1_H
#define ASR_MATRIX_JOB_V1_H

#include <linux/ioctl.h>
#include <linux/types.h>

/* Per-open registered whole-buffer handles; no user addresses or subranges. */
struct asr_matrix_job_v1 {
	__u32 abi;
	__u32 node;
	__u32 generation_lo;
	__u32 generation_hi;
	__u32 a_handle;
	__u32 b_handle;
	__u32 c_handle;
	__u32 za;
};
#define ASR_MATRIX_SUBMIT_V1 _IOW('P', 0x30, struct asr_matrix_job_v1)
#endif
