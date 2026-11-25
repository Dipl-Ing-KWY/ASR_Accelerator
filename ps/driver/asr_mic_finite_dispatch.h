/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_MIC_FINITE_DISPATCH_H
#define ASR_MIC_FINITE_DISPATCH_H
#include "asr_mic_capture_facts.h"

struct asr_mic_dispatch_plan {
    struct asr_mic_facts_expect expect;
    struct asr_mic_finite_cfg session_cfg;
    struct asr_audio_period_cfg period_cfg;
    asr_mic_facts_u64 samples, bytes;
};
struct asr_mic_dispatch_arm {
    struct asr_mic_finite_id id;
    asr_mic_facts_u32 valid, consumer_ready;
    asr_mic_facts_u32 cr, sr, curdesc, taildesc, expected_tail;
    asr_mic_facts_u32 source_status, source_error;
    asr_mic_facts_u64 source_epoch, source_limit;
};
struct asr_mic_dispatch_barrier {
    struct asr_mic_finite_id id;
    asr_mic_facts_u32 valid, irq_synced, callbacks_synced, context_refs;
};
struct asr_mic_dispatch_output {
    struct asr_mic_facts_decoded decoded;
    asr_mic_facts_u32 ready_mask;
};
enum asr_mic_facts_rc asr_mic_finite_dispatch_build_plan(const struct asr_mic_finite_id *,
                                                         asr_mic_facts_u32,
                                                         struct asr_mic_dispatch_plan *);
enum asr_mic_facts_rc asr_mic_finite_dispatch_classify_arm(const struct asr_mic_dispatch_plan *,
                                                           const struct asr_mic_finite_view *,
                                                           const struct asr_audio_period_view *,
                                                           const struct asr_mic_finite_ticket *,
                                                           const struct asr_mic_dispatch_arm *,
                                                           struct asr_mic_dispatch_output *);
enum asr_mic_facts_rc asr_mic_finite_dispatch_classify_capture(
    const struct asr_mic_dispatch_plan *, const struct asr_mic_finite_view *,
    const struct asr_audio_period_view *, asr_mic_facts_u32, const struct asr_mic_csr_snapshot *,
    const struct asr_mic_dispatch_barrier *, struct asr_mic_dispatch_output *);
#endif
