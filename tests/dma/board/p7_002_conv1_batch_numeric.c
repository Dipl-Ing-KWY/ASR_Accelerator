/* Independent numeric and failure checks for the 38-band Conv1 batch ioctl. */
#include "asr_projection_exec_uapi.h"

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define BAND_TX_BYTES 98496u
#define BAND_RX_BYTES 24576u
#define RX_POISON 0xa5u

struct cancel_context {
	volatile uint8_t *flag;
	volatile int fired;
};

static int read_exact_file(const char *path, unsigned char *buffer, size_t expected)
{
	struct stat st;
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	size_t done = 0;
	if (fd < 0) {
		perror(path);
		return -1;
	}
	if (fstat(fd, &st) < 0 || !S_ISREG(st.st_mode) || st.st_size < 0 ||
	    (uint64_t)st.st_size != expected) {
		fprintf(stderr, "%s: expected exactly %zu bytes\n", path, expected);
		close(fd);
		return -1;
	}
	while (done < expected) {
		ssize_t count = read(fd, buffer + done, expected - done);
		if (count < 0 && errno == EINTR)
			continue;
		if (count <= 0) {
			fprintf(stderr, "%s: short read\n", path);
			close(fd);
			return -1;
		}
		done += (size_t)count;
	}
	if (close(fd) < 0) {
		perror("close input");
		return -1;
	}
	return 0;
}

static int buffer_is(const unsigned char *buffer, size_t bytes, unsigned char value)
{
	size_t i;
	for (i = 0; i < bytes; ++i)
		if (buffer[i] != value)
			return 0;
	return 1;
}

static int32_t load_le_i32(const unsigned char *p)
{
	uint32_t bits = (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
		((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
	int64_t value = bits <= INT32_MAX ? (int64_t)bits : (int64_t)bits - 0x100000000LL;
	return (int32_t)value;
}

static void store_le_i32(unsigned char *p, int32_t value)
{
	uint32_t bits = (uint32_t)value;
	p[0] = (unsigned char)bits;
	p[1] = (unsigned char)(bits >> 8);
	p[2] = (unsigned char)(bits >> 16);
	p[3] = (unsigned char)(bits >> 24);
}

static int8_t load_i8(const unsigned char *p)
{
	int value = *p;
	return (int8_t)(value < 128 ? value : value - 256);
}

static void set_request(struct asr_projection_exec_conv1_batch_request *request,
			unsigned char *tx, size_t tx_bytes,
			unsigned char *rx, size_t rx_bytes,
			volatile uint8_t *cancel)
{
	memset(request, 0, sizeof(*request));
	request->run.tx_ptr = (uintptr_t)tx;
	request->run.rx_ptr = (uintptr_t)rx;
	request->run.projection = ASR_PROJECTION_EXEC_CONV1;
	request->run.tx_bytes = (uint32_t)tx_bytes;
	request->run.rx_bytes = (uint32_t)rx_bytes;
	request->cancel_ptr = (uintptr_t)cancel;
}

static int check_no_publish(const char *label,
			    const struct asr_projection_exec_conv1_batch_request *request,
			    const unsigned char *rx, size_t rx_bytes)
{
	if (request->run.job_id || request->run.completed_works) {
		fprintf(stderr, "%s published job/work counts: job=%" PRIu64 " works=%u\n",
			label, request->run.job_id, request->run.completed_works);
		return -1;
	}
	if (!buffer_is(rx, rx_bytes, RX_POISON)) {
		fprintf(stderr, "%s modified the userspace RX aggregate\n", label);
		return -1;
	}
	return 0;
}

static void *cancel_after_delay(void *opaque)
{
	struct cancel_context *context = opaque;
	struct timespec delay = {0, 20000000};
	while (nanosleep(&delay, &delay) < 0 && errno == EINTR)
		;
	__atomic_store_n(context->flag, 1, __ATOMIC_RELEASE);
	__atomic_store_n(&context->fired, 1, __ATOMIC_RELEASE);
	return NULL;
}

static int run_delayed_cancel(int device, unsigned char *tx, unsigned char *rx)
{
	struct asr_projection_exec_conv1_batch_request request;
	struct cancel_context context;
	pthread_t thread;
	volatile uint8_t cancel = 0;
	int ioctl_result, ioctl_errno;

	context.flag = &cancel;
	context.fired = 0;
	memset(rx, RX_POISON, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES);
	set_request(&request, tx, ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES,
		    rx, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES, &cancel);
	if (pthread_create(&thread, NULL, cancel_after_delay, &context)) {
		perror("pthread_create cancellation timer");
		return -1;
	}
	errno = 0;
	ioctl_result = ioctl(device, ASR_PROJECTION_EXEC_CONV1_BATCH, &request);
	ioctl_errno = errno;
	if (pthread_join(thread, NULL)) {
		perror("pthread_join cancellation timer");
		return -1;
	}
	if (!__atomic_load_n(&context.fired, __ATOMIC_ACQUIRE) ||
	    ioctl_result != -1 || ioctl_errno != ECANCELED) {
		fprintf(stderr, "delayed batch cancellation expected ECANCELED after timer: rc/errno=%d/%d fired=%d\n",
			ioctl_result, ioctl_errno,
			__atomic_load_n(&context.fired, __ATOMIC_ACQUIRE));
		return -1;
	}
	if (check_no_publish("delayed cancellation", &request, rx,
			     ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES))
		return -1;
	puts("P7_002_CONV1_BATCH_CANCEL PASS scheduled_ms=20 errno=ECANCELED no_publish=1");
	return 0;
}

int main(int argc, char **argv)
{
	unsigned char *band_tx = NULL, *band_golden = NULL, *batch_tx = NULL;
	unsigned char *batch_rx = NULL, *batch_expected = NULL;
	struct asr_projection_exec_conv1_batch_request malformed, cancelled, request;
	volatile uint8_t cancel = 0;
	uint64_t job_id;
	size_t band, offset;
	int device = -1, result = 1, ioctl_result, ioctl_errno;
	int guard_fault = 0, delayed_cancel = 0;

	if (argc == 4 && !strcmp(argv[1], "--guard-fault"))
		guard_fault = 1;
	else if (argc == 4 && !strcmp(argv[1], "--cancel"))
		delayed_cancel = 1;
	else if (argc == 4 && !strcmp(argv[3], "--guard-fault"))
		guard_fault = 1;
	else if (argc == 4 && !strcmp(argv[3], "--cancel"))
		delayed_cancel = 1;
	else if (argc != 3) {
		fprintf(stderr, "usage: %s [--guard-fault|--cancel] BAND_TX_98496.bin BAND_GOLDEN_24576.bin\n",
			argv[0]);
		return 2;
	}
	if (guard_fault || delayed_cancel) {
		if (argv[1][0] == '-') {
			char *input = argv[2];
			argv[2] = argv[3];
			argv[1] = input;
		}
	}
	band_tx = malloc(BAND_TX_BYTES);
	band_golden = malloc(BAND_RX_BYTES);
	batch_tx = malloc(ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES);
	batch_rx = malloc(ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES);
	batch_expected = malloc(ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES);
	if (!band_tx || !band_golden || !batch_tx || !batch_rx || !batch_expected) {
		fputs("allocation failed\n", stderr);
		goto done;
	}
	if (read_exact_file(argv[1], band_tx, BAND_TX_BYTES) ||
	    read_exact_file(argv[2], band_golden, BAND_RX_BYTES))
		goto done;
	for (band = 0; band < ASR_PROJECTION_EXEC_CONV1_BATCH_BANDS; ++band) {
		unsigned char *work0;
		unsigned int old_a, new_a;
		int delta;
		size_t n;
		memcpy(batch_tx + band * BAND_TX_BYTES, band_tx, BAND_TX_BYTES);
		memcpy(batch_expected + band * BAND_RX_BYTES, band_golden, BAND_RX_BYTES);
		/* Unique W0 stamp per band catches swapped or duplicated band outputs. */
		work0 = batch_tx + band * BAND_TX_BYTES;
		old_a = work0[8];
		new_a = (old_a + (unsigned int)band) & 0xffu;
		work0[8] = (unsigned char)new_a;
		delta = (int)new_a - (int)old_a;
		for (n = 0; n < 16; ++n) {
			unsigned char *expected = batch_expected + band * BAND_RX_BYTES + n * 4;
			int64_t adjusted = (int64_t)load_le_i32(expected) +
				(int64_t)delta * (int64_t)load_i8(work0 + 1032 + n);
			if (adjusted < INT32_MIN || adjusted > INT32_MAX) {
				fprintf(stderr, "band %zu stamped Golden overflows INT32 at N=%zu\n", band, n);
				goto done;
			}
			store_le_i32(expected, (int32_t)adjusted);
		}
	}
	device = open("/dev/asr-projection-exec", O_RDWR | O_CLOEXEC);
	if (device < 0) {
		perror("open /dev/asr-projection-exec");
		goto done;
	}

	/* Invalid batch size must fail without publishing state or changing RX. */
	memset(batch_rx, RX_POISON, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES);
	set_request(&malformed, batch_tx,
		    ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES - 1u, batch_rx,
		    ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES, &cancel);
	errno = 0;
	ioctl_result = ioctl(device, ASR_PROJECTION_EXEC_CONV1_BATCH, &malformed);
	ioctl_errno = errno;
	if (ioctl_result != -1 || ioctl_errno != EMSGSIZE ||
	    check_no_publish("invalid batch length", &malformed, batch_rx,
			     ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES)) {
		fprintf(stderr, "invalid batch length expected EMSGSIZE: rc/errno=%d/%d\n",
			ioctl_result, ioctl_errno);
		goto done;
	}

	/* A pre-cancelled batch must be rejected before any DMA work is issued. */
	__atomic_store_n(&cancel, 1, __ATOMIC_RELEASE);
	memset(batch_rx, RX_POISON, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES);
	set_request(&cancelled, batch_tx, ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES,
		    batch_rx, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES, &cancel);
	errno = 0;
	ioctl_result = ioctl(device, ASR_PROJECTION_EXEC_CONV1_BATCH, &cancelled);
	ioctl_errno = errno;
	if (ioctl_result != -1 || ioctl_errno != ECANCELED ||
	    check_no_publish("pre-cancelled batch", &cancelled, batch_rx,
			     ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES)) {
		fprintf(stderr, "pre-cancel expected ECANCELED: rc/errno=%d/%d\n",
			ioctl_result, ioctl_errno);
		goto done;
	}
	printf("P7_002_CONV1_BATCH_REJECT PASS bad_length_errno=EMSGSIZE pre_cancel_errno=ECANCELED no_publish=1\n");

	if (delayed_cancel) {
		__atomic_store_n(&cancel, 0, __ATOMIC_RELEASE);
		if (run_delayed_cancel(device, batch_tx, batch_rx))
			goto done;
	}

	if (guard_fault) {
		__atomic_store_n(&cancel, 0, __ATOMIC_RELEASE);
		memset(batch_rx, RX_POISON, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES);
		set_request(&request, batch_tx, ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES,
			    batch_rx, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES, &cancel);
		errno = 0;
		ioctl_result = ioctl(device, ASR_PROJECTION_EXEC_CONV1_BATCH, &request);
		ioctl_errno = errno;
		if (ioctl_result != -1 || ioctl_errno != EIO ||
		    check_no_publish("injected guard fault", &request, batch_rx,
				     ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES)) {
			fprintf(stderr, "guard fault expected EIO: rc/errno=%d/%d\n",
				ioctl_result, ioctl_errno);
			goto done;
		}
		puts("P7_002_CONV1_BATCH_GUARD_FAULT PASS errno=EIO failed_job_zero=1 failed_works_zero=1 rx_poison_intact=1");
	}

	__atomic_store_n(&cancel, 0, __ATOMIC_RELEASE);
	memset(batch_rx, RX_POISON, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES);
	set_request(&request, batch_tx, ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES,
		    batch_rx, ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES, &cancel);
	if (ioctl(device, ASR_PROJECTION_EXEC_CONV1_BATCH, &request) != 0) {
		perror("ASR_PROJECTION_EXEC_CONV1_BATCH Conv1 38-band request");
		goto done;
	}
	if (!request.run.job_id || request.run.projection != ASR_PROJECTION_EXEC_CONV1 ||
	    request.run.tx_bytes != ASR_PROJECTION_EXEC_CONV1_BATCH_TX_BYTES ||
	    request.run.rx_bytes != ASR_PROJECTION_EXEC_CONV1_BATCH_RX_BYTES ||
	    request.run.completed_works != ASR_PROJECTION_EXEC_CONV1_BATCH_WORKS) {
		fprintf(stderr, "batch completion mismatch: job=%" PRIu64 " projection=%u tx=%u rx=%u works=%u\n",
			request.run.job_id, request.run.projection, request.run.tx_bytes,
			request.run.rx_bytes, request.run.completed_works);
		goto done;
	}
	for (band = 0; band < ASR_PROJECTION_EXEC_CONV1_BATCH_BANDS; ++band) {
		const unsigned char *actual = batch_rx + band * BAND_RX_BYTES;
		const unsigned char *expected = batch_expected + band * BAND_RX_BYTES;
		if (memcmp(actual, expected, BAND_RX_BYTES)) {
			for (offset = 0; offset < BAND_RX_BYTES; ++offset) {
				if (actual[offset] != expected[offset]) {
					fprintf(stderr, "batch band %zu byte mismatch at %zu: got=%02x expected=%02x\n",
						band, offset, actual[offset], expected[offset]);
					break;
				}
			}
			goto done;
		}
	}
	job_id = request.run.job_id;
	printf("P7_002_CONV1_BATCH PASS projection=174 bands=38 job_id=%" PRIu64
	       " works=912 tx_bytes=3742848 rx_bytes=933888 all_band_goldens_match=1"
	       " guard_fault=%d delayed_cancel=%d bad_length_rejected=1 pre_cancel_rejected=1\n",
	       job_id, guard_fault, delayed_cancel);
	result = 0;

done:
	if (device >= 0)
		close(device);
	free(batch_rx);
	free(batch_expected);
	free(batch_tx);
	free(band_golden);
	free(band_tx);
	return result;
}
