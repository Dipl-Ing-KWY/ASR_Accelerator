/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_MIC_ARCHIVE_H
#define ASR_MIC_ARCHIVE_H

#include "asr_mic_finite_session.h"
#include <linux/device.h>
#include <linux/miscdevice.h>
#include <linux/mutex.h>
#include <linux/types.h>

/* The record owns a private immutable copy, never a DMA allocation. */
struct asr_mic_archive_record;
struct asr_mic_archive_meta {
    struct asr_mic_finite_id id;
    u32 mode;
    u64 sample_count;
    u32 crc32;
};
struct asr_mic_archive_seal {
    struct asr_mic_finite_id id;
    u64 expected_bytes;
    u32 source_crc32, axis_crc32, cpu_crc32;
};
/* Owner serializes register/unregister; storage survives unregister return. */
struct asr_mic_archive_registry {
    struct mutex lock;
    struct miscdevice misc;
    struct asr_mic_archive_record *record;
    int result;
    bool initialized, registered, closing;
};
struct asr_mic_archive_view {
    int result;
    u32 registered, closing, published, registry_refs;
};
struct asr_mic_archive_stats {
    u64 record_gets, record_puts, records_freed, live_records, reader_refs, archive_bytes;
};
struct asr_mic_archive_record *
asr_mic_archive_record_create(const void *data, size_t bytes,
                              const struct asr_mic_archive_meta *meta);
void asr_mic_archive_record_get(struct asr_mic_archive_record *record);
void asr_mic_archive_record_put(struct asr_mic_archive_record *record);
int asr_mic_archive_register(struct asr_mic_archive_registry *reg, struct device *parent,
                             const char *name);
int asr_mic_archive_publish(struct asr_mic_archive_registry *reg,
                            struct asr_mic_archive_record *record,
                            const struct asr_mic_finite_view *view,
                            const struct asr_mic_archive_seal *seal);
int asr_mic_archive_set_failure(struct asr_mic_archive_registry *reg, int error);
void asr_mic_archive_unregister(struct asr_mic_archive_registry *reg);
void asr_mic_archive_observe(struct asr_mic_archive_registry *reg,
                             struct asr_mic_archive_view *view);
void asr_mic_archive_get_stats(struct asr_mic_archive_stats *stats);
#endif
