// SPDX-License-Identifier: GPL-2.0
#include "asr_mic_archive.h"

#include <linux/crc32.h>
#include <linux/err.h>
#include <linux/fs.h>
#include <linux/kref.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/overflow.h>
#include <linux/slab.h>
#include <linux/spinlock.h>
#include <linux/uaccess.h>
#include <linux/vmalloc.h>

struct asr_mic_archive_record {
    struct kref refs;
    struct asr_mic_archive_meta meta;
    size_t bytes;
    u8 *data;
};
static DEFINE_SPINLOCK(stats_lock);
static struct asr_mic_archive_stats archive_stats;

static void count_inc(u64 *value) {
    if (*value != ~(u64)0)
        ++*value;
}
static bool same_id(const struct asr_mic_finite_id *a, const struct asr_mic_finite_id *b) {
    return a->session_id == b->session_id && a->capture_epoch == b->capture_epoch;
}
static void record_destroy(struct kref *ref) {
    struct asr_mic_archive_record *r = container_of(ref, struct asr_mic_archive_record, refs);
    unsigned long flags;
    spin_lock_irqsave(&stats_lock, flags);
    count_inc(&archive_stats.records_freed);
    --archive_stats.live_records;
    archive_stats.archive_bytes -= r->bytes;
    spin_unlock_irqrestore(&stats_lock, flags);
    kvfree(r->data);
    kfree(r);
}
struct asr_mic_archive_record *
asr_mic_archive_record_create(const void *data, size_t bytes,
                              const struct asr_mic_archive_meta *meta) {
    struct asr_mic_archive_record *r;
    unsigned long flags;
    size_t i;
    u64 expected;
    if (!data || !meta || !meta->id.session_id || !meta->id.capture_epoch || meta->mode > 1)
        return ERR_PTR(-EINVAL);
    expected = meta->mode ? 4096ULL * 64 : 4096ULL * 2;
    if (meta->sample_count != expected || bytes != (size_t)(expected * 4))
        return ERR_PTR(-EINVAL);
    r = kzalloc(sizeof(*r), GFP_KERNEL);
    if (!r)
        return ERR_PTR(-ENOMEM);
    r->data = kvmalloc(bytes, GFP_KERNEL);
    if (!r->data) {
        kfree(r);
        return ERR_PTR(-ENOMEM);
    }
    memcpy(r->data, data, bytes);
    for (i = 0; i < bytes; i += 4) {
        if (r->data[i + 3] != ((r->data[i + 2] & 0x80) ? 0xff : 0x00))
            goto bad_data;
    }
    if ((crc32_le(~0U, r->data, bytes) ^ ~0U) != meta->crc32)
        goto bad_data;
    r->meta = *meta;
    r->bytes = bytes;
    kref_init(&r->refs);
    spin_lock_irqsave(&stats_lock, flags);
    count_inc(&archive_stats.record_gets);
    ++archive_stats.live_records;
    archive_stats.archive_bytes += bytes;
    spin_unlock_irqrestore(&stats_lock, flags);
    return r;
bad_data:
    kvfree(r->data);
    kfree(r);
    return ERR_PTR(-EBADMSG);
}
void asr_mic_archive_record_get(struct asr_mic_archive_record *r) {
    unsigned long flags;
    kref_get(&r->refs);
    spin_lock_irqsave(&stats_lock, flags);
    count_inc(&archive_stats.record_gets);
    spin_unlock_irqrestore(&stats_lock, flags);
}
void asr_mic_archive_record_put(struct asr_mic_archive_record *r) {
    unsigned long flags;
    spin_lock_irqsave(&stats_lock, flags);
    count_inc(&archive_stats.record_puts);
    spin_unlock_irqrestore(&stats_lock, flags);
    kref_put(&r->refs, record_destroy);
}
void asr_mic_archive_get_stats(struct asr_mic_archive_stats *stats) {
    unsigned long flags;
    if (!stats)
        return;
    spin_lock_irqsave(&stats_lock, flags);
    *stats = archive_stats;
    spin_unlock_irqrestore(&stats_lock, flags);
}
static int archive_open(struct inode *inode, struct file *file) {
    struct miscdevice *misc = file->private_data;
    struct asr_mic_archive_registry *reg =
        container_of(misc, struct asr_mic_archive_registry, misc);
    struct asr_mic_archive_record *r;
    unsigned long flags;
    int ret = 0;
    (void)inode;
    if ((file->f_flags & O_ACCMODE) != O_RDONLY || (file->f_flags & O_TRUNC))
        return -EACCES;
    mutex_lock(&reg->lock);
    if (reg->closing)
        ret = -ENODEV;
    else if (!reg->record)
        ret = reg->result == -EINPROGRESS ? -EAGAIN : reg->result;
    else {
        r = reg->record;
        asr_mic_archive_record_get(r);
        spin_lock_irqsave(&stats_lock, flags);
        ++archive_stats.reader_refs;
        spin_unlock_irqrestore(&stats_lock, flags);
        file->private_data = r;
        file->f_pos = 0;
        file->f_mode |= FMODE_ATOMIC_POS;
    }
    mutex_unlock(&reg->lock);
    return ret;
}
static ssize_t archive_read(struct file *file, char __user *buffer, size_t count, loff_t *pos) {
    struct asr_mic_archive_record *r = file->private_data;
    return simple_read_from_buffer(buffer, count, pos, r->data, r->bytes);
}
static loff_t archive_llseek(struct file *file, loff_t offset, int whence) {
    struct asr_mic_archive_record *r = file->private_data;
    loff_t base, next;
    switch (whence) {
    case SEEK_SET:
        base = 0;
        break;
    case SEEK_CUR:
        base = file->f_pos;
        break;
    case SEEK_END:
        base = (loff_t)r->bytes;
        break;
    default:
        return -EINVAL;
    }
    if (check_add_overflow(base, offset, &next) || next < 0 || next > (loff_t)r->bytes)
        return -EINVAL;
    return fixed_size_llseek(file, offset, whence, r->bytes);
}
static int archive_release(struct inode *inode, struct file *file) {
    struct asr_mic_archive_record *r = file->private_data;
    unsigned long flags;
    (void)inode;
    spin_lock_irqsave(&stats_lock, flags);
    --archive_stats.reader_refs;
    spin_unlock_irqrestore(&stats_lock, flags);
    asr_mic_archive_record_put(r);
    return 0;
}
static int archive_mmap(struct file *file, struct vm_area_struct *vma) {
    (void)file;
    (void)vma;
    return -ENODEV;
}
static long archive_ioctl(struct file *file, unsigned int cmd, unsigned long arg) {
    (void)file;
    (void)cmd;
    (void)arg;
    return -ENOTTY;
}
static const struct file_operations archive_fops = {
    .owner = THIS_MODULE,
    .open = archive_open,
    .read = archive_read,
    .llseek = archive_llseek,
    .release = archive_release,
    .mmap = archive_mmap,
    .unlocked_ioctl = archive_ioctl,
#ifdef CONFIG_COMPAT
    .compat_ioctl = archive_ioctl,
#endif
};
int asr_mic_archive_register(struct asr_mic_archive_registry *reg, struct device *parent,
                             const char *name) {
    int ret;
    if (!reg || !name || !*name || reg->initialized)
        return -EINVAL;
    mutex_init(&reg->lock);
    reg->initialized = true;
    reg->result = -EINPROGRESS;
    reg->misc.minor = MISC_DYNAMIC_MINOR;
    reg->misc.name = name;
    reg->misc.parent = parent;
    reg->misc.mode = 0400;
    reg->misc.fops = &archive_fops;
    ret = misc_register(&reg->misc);
    if (ret)
        return ret;
    mutex_lock(&reg->lock);
    reg->registered = true;
    mutex_unlock(&reg->lock);
    return 0;
}
int asr_mic_archive_publish(struct asr_mic_archive_registry *reg, struct asr_mic_archive_record *r,
                            const struct asr_mic_finite_view *v,
                            const struct asr_mic_archive_seal *seal) {
    int ret = 0;
    if (!reg || !reg->initialized || IS_ERR_OR_NULL(r) || !v || !seal)
        return -EINVAL;
    mutex_lock(&reg->lock);
    if (reg->closing || !reg->registered)
        ret = -ENODEV;
    else if (reg->result != -EINPROGRESS)
        ret = -EALREADY;
    else if (!same_id(&r->meta.id, &v->id) || !same_id(&r->meta.id, &seal->id) ||
             v->expected_bytes != r->bytes || seal->expected_bytes != r->bytes ||
             r->meta.crc32 != seal->source_crc32 || r->meta.crc32 != seal->axis_crc32 ||
             r->meta.crc32 != seal->cpu_crc32)
        ret = -EINVAL;
    else if (v->phase == ASR_MIC_FINITE_PHASE_TERMINAL &&
             v->result != ASR_MIC_FINITE_RESULT_SUCCESS)
        ret = -EINVAL;
    else if (v->phase != ASR_MIC_FINITE_PHASE_TERMINAL ||
             v->result != ASR_MIC_FINITE_RESULT_SUCCESS || v->record_sealed != 1 ||
             v->record_published != 1 || v->publication_count != 1 || v->resources_released != 1 ||
             v->release_allowed != 1 || v->device_offline != 0)
        ret = -EAGAIN;
    else {
        asr_mic_archive_record_get(r);
        reg->record = r;
        reg->result = 0;
    }
    mutex_unlock(&reg->lock);
    return ret;
}
int asr_mic_archive_set_failure(struct asr_mic_archive_registry *reg, int error) {
    int ret = 0;
    if (!reg || !reg->initialized ||
        (error != -EIO && error != -ECANCELED && error != -ETIMEDOUT && error != -ENODEV))
        return -EINVAL;
    mutex_lock(&reg->lock);
    if (reg->closing || !reg->registered)
        ret = -ENODEV;
    else if (reg->result != -EINPROGRESS)
        ret = -EALREADY;
    else
        reg->result = error;
    mutex_unlock(&reg->lock);
    return ret;
}
void asr_mic_archive_unregister(struct asr_mic_archive_registry *reg) {
    struct asr_mic_archive_record *r;
    bool was_registered;
    if (!reg || !reg->initialized)
        return;
    mutex_lock(&reg->lock);
    if (reg->closing) {
        mutex_unlock(&reg->lock);
        return;
    }
    reg->closing = true;
    r = reg->record;
    reg->record = NULL;
    was_registered = reg->registered;
    reg->registered = false;
    mutex_unlock(&reg->lock);
    /* misc_open holds misc_mtx while invoking us; never invert this ordering. */
    if (was_registered)
        misc_deregister(&reg->misc);
    if (r)
        asr_mic_archive_record_put(r);
}
void asr_mic_archive_observe(struct asr_mic_archive_registry *reg,
                             struct asr_mic_archive_view *view) {
    if (!reg || !view || !reg->initialized)
        return;
    mutex_lock(&reg->lock);
    view->result = reg->result;
    view->registered = reg->registered;
    view->closing = reg->closing;
    view->published = reg->result == 0;
    view->registry_refs = reg->record != NULL;
    mutex_unlock(&reg->lock);
}
