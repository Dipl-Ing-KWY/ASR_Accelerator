// Synthetic Linux VFS archive fixture; no DT, DMA, CSR or real MIC access.
#include "asr_mic_archive.h"
#include <linux/crc32.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/moduleparam.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/vmalloc.h>

static bool allow_synthetic_archive;
static char *mode;
static unsigned long long epoch;
module_param(allow_synthetic_archive, bool, 0444);
module_param(mode, charp, 0444);
module_param(epoch, ullong, 0444);
static struct asr_mic_archive_registry registry;
static unsigned int periods;
static DEFINE_MUTEX(fixture_lock);
static bool detached;

static int publish_record(void)
{
	struct asr_mic_archive_meta meta = {0};
	struct asr_mic_archive_seal seal = {0}, other_seal;
	struct asr_mic_finite_view view = {0}, bad;
	struct asr_mic_archive_record *rec, *other = NULL;
	unsigned char *data;
	size_t bytes = (size_t)periods * 4096u * 4u, i;
	u32 crc;
	int rc;
	data = kvmalloc(bytes, GFP_KERNEL);
	if (!data)
		return -ENOMEM;
	for (i = 0; i < bytes / 4; i++) {
		u32 w;
		if (i == 0)
			w = 0xff800000u;
		else if (i == 1)
			w = 0xffffffffu;
		else if (i == 2)
			w = 0;
		else if (i == 3)
			w = 1;
		else if (i == 4)
			w = 0x007fffffu;
		else {
			w = (u32)((i * 65537u + (epoch & 0xffffffu) * 257u + 0x123456u) &
			          0xffffffu);
			if (w & 0x800000u)
				w |= 0xff000000u;
		}
		data[4 * i] = (u8)w;
		data[4 * i + 1] = (u8)(w >> 8);
		data[4 * i + 2] = (u8)(w >> 16);
		data[4 * i + 3] = (u8)(w >> 24);
	}
	crc = crc32_le(~0u, data, bytes) ^ ~0u;
	meta.id.session_id = 1;
	meta.id.capture_epoch = epoch;
	meta.mode = periods == 2 ? 0 : 1;
	meta.sample_count = bytes / 4;
	meta.crc32 = crc;
	/* Malformed metadata, short buffer, wrong CRC and bad sign must not allocate. */
	rec = asr_mic_archive_record_create(data, bytes - 1, &meta);
	if (!IS_ERR(rec)) {
		asr_mic_archive_record_put(rec);
		rc = -EINVAL;
		goto out_data;
	}
	if (PTR_ERR(rec) != -EINVAL) {
		rc = -EINVAL;
		goto out_data;
	}
	meta.crc32 ^= 1;
	rec = asr_mic_archive_record_create(data, bytes, &meta);
	meta.crc32 ^= 1;
	if (!IS_ERR(rec)) {
		asr_mic_archive_record_put(rec);
		rc = -EINVAL;
		goto out_data;
	}
	if (PTR_ERR(rec) != -EBADMSG) {
		rc = -EINVAL;
		goto out_data;
	}
	data[3] = 0;
	rec = asr_mic_archive_record_create(data, bytes, &meta);
	data[3] = 0xff;
	if (!IS_ERR(rec)) {
		asr_mic_archive_record_put(rec);
		rc = -EINVAL;
		goto out_data;
	}
	if (PTR_ERR(rec) != -EBADMSG) {
		rc = -EINVAL;
		goto out_data;
	}
	rec = asr_mic_archive_record_create(data, bytes, &meta);
	if (IS_ERR(rec)) {
		rc = PTR_ERR(rec);
		goto out_data;
	}
	/* Build a genuinely different record to test no replacement after publish. */
	data[0] ^= 1;
	meta.crc32 = crc32_le(~0u, data, bytes) ^ ~0u;
	other = asr_mic_archive_record_create(data, bytes, &meta);
	if (IS_ERR(other)) {
		rc = PTR_ERR(other);
		other = NULL;
		goto out_rec;
	}
	/* Both records must own private copies, independent of this input buffer. */
	memset(data, 0xa5, bytes);
	kvfree(data);
	data = NULL;
	seal.id = meta.id;
	seal.expected_bytes = bytes;
	seal.source_crc32 = crc;
	seal.axis_crc32 = crc;
	seal.cpu_crc32 = crc;
	view.id = meta.id;
	view.phase = ASR_MIC_FINITE_PHASE_TERMINAL;
	view.result = ASR_MIC_FINITE_RESULT_SUCCESS;
	view.record_sealed = 1;
	view.record_published = 1;
	view.publication_count = 1;
	view.resources_released = 1;
	view.release_allowed = 1;
	view.expected_bytes = bytes;
	bad = view;
	bad.record_sealed = 0;
	rc = asr_mic_archive_publish(&registry, rec, &bad, &seal);
	if (rc != -EAGAIN) {
		rc = -EINVAL;
		goto out_rec;
	}
	bad = view;
	bad.release_allowed = 0;
	rc = asr_mic_archive_publish(&registry, rec, &bad, &seal);
	if (rc != -EAGAIN) {
		rc = -EINVAL;
		goto out_rec;
	}
	bad = view;
	bad.id.capture_epoch++;
	rc = asr_mic_archive_publish(&registry, rec, &bad, &seal);
	if (rc != -EINVAL) {
		rc = -EINVAL;
		goto out_rec;
	}
	rc = asr_mic_archive_publish(&registry, rec, &view, &seal);
	if (rc)
		goto out_rec;
	other_seal = seal;
	other_seal.source_crc32 = meta.crc32;
	other_seal.axis_crc32 = meta.crc32;
	other_seal.cpu_crc32 = meta.crc32;
	rc = asr_mic_archive_publish(&registry, other, &view, &other_seal);
	if (rc != -EALREADY) {
		rc = -EINVAL;
		goto out_rec;
	}
	rc = 0;
out_rec:
	if (other)
		asr_mic_archive_record_put(other);
	asr_mic_archive_record_put(rec);
out_data:
	kvfree(data);
	return rc;
}
static int command_set(const char *val, const struct kernel_param *kp)
{
	struct asr_mic_archive_view v;
	int rc;
	(void)kp;
	mutex_lock(&fixture_lock);
	asr_mic_archive_observe(&registry, &v);
	if (detached) {
		rc = -EALREADY;
		goto out;
	}
	if (sysfs_streq(val, "detach")) {
		detached = true;
		asr_mic_archive_unregister(&registry);
		rc = 0;
		goto out;
	}
	if (v.result != -EINPROGRESS) {
		rc = -EALREADY;
		goto out;
	}
	if (sysfs_streq(val, "publish"))
		rc = publish_record();
	else if (sysfs_streq(val, "error"))
		rc = asr_mic_archive_set_failure(&registry, -EIO);
	else if (sysfs_streq(val, "cancel"))
		rc = asr_mic_archive_set_failure(&registry, -ECANCELED);
	else if (sysfs_streq(val, "timeout"))
		rc = asr_mic_archive_set_failure(&registry, -ETIMEDOUT);
	else if (sysfs_streq(val, "offline"))
		rc = asr_mic_archive_set_failure(&registry, -ENODEV);
	else
		rc = -EINVAL;
out:
	mutex_unlock(&fixture_lock);
	return rc;
}
static const struct kernel_param_ops command_ops = {.set = command_set};
module_param_cb(command, &command_ops, NULL, 0200);
static int status_get(char *buffer, const struct kernel_param *kp)
{
	struct asr_mic_archive_view v;
	struct asr_mic_archive_stats s;
	(void)kp;
	mutex_lock(&fixture_lock);
	asr_mic_archive_observe(&registry, &v);
	asr_mic_archive_get_stats(&s);
	mutex_unlock(&fixture_lock);
	return scnprintf(buffer, PAGE_SIZE,
	                 "version=1 synthetic=1 result=%d registered=%u closing=%u published=%u "
	                 "registry_refs=%u reader_refs=%llu live_records=%llu record_gets=%llu "
	                 "record_puts=%llu records_freed=%llu archive_bytes=%llu\n",
	                 v.result, v.registered, v.closing, v.published, v.registry_refs,
	                 (unsigned long long)s.reader_refs, (unsigned long long)s.live_records,
	                 (unsigned long long)s.record_gets, (unsigned long long)s.record_puts,
	                 (unsigned long long)s.records_freed, (unsigned long long)s.archive_bytes);
}
static const struct kernel_param_ops status_ops = {.get = status_get};
module_param_cb(status, &status_ops, NULL, 0444);
static int __init fixture_init(void)
{
	if (!allow_synthetic_archive)
		return -EPERM;
	if (!mode || !epoch)
		return -EINVAL;
	if (!strcmp(mode, "short"))
		periods = 2;
	else if (!strcmp(mode, "long"))
		periods = 64;
	else
		return -EINVAL;
	return asr_mic_archive_register(&registry, NULL, "asr_mic_archive_test");
}
static void __exit fixture_exit(void)
{
	asr_mic_archive_unregister(&registry);
}
module_init(fixture_init);
module_exit(fixture_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Synthetic finite MIC archive VFS test fixture; not a MIC capture driver");
