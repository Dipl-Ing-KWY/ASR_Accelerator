/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
#ifndef ASR_ACCELERATOR_UAPI_H
#define ASR_ACCELERATOR_UAPI_H

#include <linux/ioctl.h>
#include <linux/types.h>

/* P3-002 staging draft. This ABI is not frozen for deployment. */
#define ASR_STAGING_ABI_VERSION 1U
#define ASR_STAGING_IOC_MAGIC 0xb7

#define ASR_STAGING_CAP_COHERENT (1U << 0)
#define ASR_STAGING_CAP_TX_MMAP  (1U << 1)
#define ASR_STAGING_CAP_FIXED_SUBMIT (1U << 2)

#define ASR_STAGING_ROLE_TX        1U
#define ASR_STAGING_ROLE_RX        2U
#define ASR_STAGING_ROLE_AGGREGATE 3U

#define ASR_STAGING_PROJECTION_OUT  1U
#define ASR_STAGING_PROJECTION_FFN3 2U

struct asr_staging_header {
    __u32 size;
    __u16 version;
    __u16 flags;
};

struct asr_staging_caps {
    struct asr_staging_header header;
    __u32 capabilities;
    __u32 page_shift;
    __aligned_u64 pool_bytes;
    __aligned_u64 used_bytes;
    __aligned_u64 max_buffer_bytes;
    __aligned_u64 reserved;
};

struct asr_staging_alloc {
    struct asr_staging_header header;
    __u32 role;
    __u32 reserved;
    __aligned_u64 length_bytes;
    __aligned_u64 mapped_bytes;
    __aligned_u64 handle;
    __aligned_u64 generation;
    __aligned_u64 mmap_offset;
};

struct asr_staging_release {
    struct asr_staging_header header;
    __aligned_u64 handle;
    __aligned_u64 generation;
    __aligned_u64 reserved;
};

struct asr_staging_ref {
    __aligned_u64 handle;
    __aligned_u64 generation;
};

/* Whole logical allocations at offset zero. The kernel owns the work table.
 * Submit reserves a local snapshot only. It cannot start hardware.
 */
struct asr_staging_submit {
    struct asr_staging_header header;
    __u32 projection_id;
    __u32 reserved;
    __u8 schedule_sha256[32];
    struct asr_staging_ref tx;
    struct asr_staging_ref rx;
    struct asr_staging_ref aggregate;
    __aligned_u64 token;
};

struct asr_staging_discard {
    struct asr_staging_header header;
    __aligned_u64 token;
    __aligned_u64 reserved;
};

/* Set header.size/version, then initialize all other fields to zero except
 * explicitly documented request inputs. mmap_offset is a byte offset.
 */
#define ASR_STAGING_QUERY _IOWR(ASR_STAGING_IOC_MAGIC, 0, struct asr_staging_caps)
#define ASR_STAGING_ALLOC _IOWR(ASR_STAGING_IOC_MAGIC, 1, struct asr_staging_alloc)
#define ASR_STAGING_RELEASE _IOW(ASR_STAGING_IOC_MAGIC, 2, struct asr_staging_release)
#define ASR_STAGING_SUBMIT_FIXED _IOWR(ASR_STAGING_IOC_MAGIC, 3, struct asr_staging_submit)
#define ASR_STAGING_DISCARD_FIXED _IOW(ASR_STAGING_IOC_MAGIC, 4, struct asr_staging_discard)

#endif
