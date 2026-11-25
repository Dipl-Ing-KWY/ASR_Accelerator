/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_MIC_CAPTURE_FACTS_H
#define ASR_MIC_CAPTURE_FACTS_H
#include "asr_mic_finite_session.h"
#ifdef __KERNEL__
#include <linux/types.h>
typedef u32 asr_mic_facts_u32;
typedef u64 asr_mic_facts_u64;
#else
#include <stdint.h>
typedef uint32_t asr_mic_facts_u32;
typedef uint64_t asr_mic_facts_u64;
#endif

enum asr_mic_facts_rc {
    ASR_MIC_FACTS_RC_OK = 0,
    ASR_MIC_FACTS_RC_INVALID = 1,
    ASR_MIC_FACTS_RC_IO = 2,
    ASR_MIC_FACTS_RC_NOT_READY = 3,
    ASR_MIC_FACTS_RC_STALE = 4,
    ASR_MIC_FACTS_RC_UNSTABLE = 5,
    ASR_MIC_FACTS_RC_PROTOCOL = 6,
    ASR_MIC_FACTS_RC_SOURCE_ERROR = 7,
    ASR_MIC_FACTS_RC_COUNTS = 8,
    ASR_MIC_FACTS_RC_CRC = 9,
    ASR_MIC_FACTS_RC_CLOCK = 10,
    ASR_MIC_FACTS_RC_DMA_ERROR = 11,
    ASR_MIC_FACTS_RC_UNSAFE = 12
};
struct asr_mic_facts_expect {
    struct asr_mic_finite_id id;
    asr_mic_facts_u32 mode;
};
struct asr_mic_csr_io {
    void *opaque;
    int (*read32)(void *, asr_mic_facts_u32, asr_mic_facts_u32 *);
};
struct asr_mic_csr_snapshot {
    asr_mic_facts_u32 regs[48];
    asr_mic_facts_u64 valid_mask;
    asr_mic_facts_u32 status_before, error_before, status_after, error_after;
    asr_mic_facts_u64 epoch_before, epoch_after;
    asr_mic_facts_u32 anchors_valid, io_failed_offset;
    int io_error;
};
struct asr_mic_dma_stop_diagnostics {
    struct asr_mic_finite_id id;
    asr_mic_facts_u32 valid;
    int terminate_rc;
    asr_mic_facts_u32 cr, sr, irq_synced, callbacks_synced, context_refs, executor_refs;
};
struct asr_mic_facts_decoded {
    struct asr_mic_finite_facts facts;
    asr_mic_facts_u32 reason, raw_error_mask, period_proof_mask;
};
enum asr_mic_facts_rc asr_mic_capture_facts_read_final(const struct asr_mic_csr_io *,
                                                       struct asr_mic_csr_snapshot *);
enum asr_mic_facts_rc asr_mic_capture_facts_classify_prefix(const struct asr_mic_csr_snapshot *);
enum asr_mic_facts_rc asr_mic_capture_facts_decode_final(const struct asr_mic_facts_expect *,
                                                         const struct asr_mic_csr_snapshot *,
                                                         struct asr_mic_facts_decoded *);
enum asr_mic_facts_rc asr_mic_capture_facts_decode_stop(const struct asr_mic_facts_expect *,
                                                        const struct asr_mic_dma_stop_diagnostics *,
                                                        struct asr_mic_facts_decoded *);
#endif
