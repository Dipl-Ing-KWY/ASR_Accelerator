/* Verify native Conv1 guard failure does not publish output and can recover. */
#include "asr_projection_exec_uapi.h"

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

#define CONV1_BAND_WORKS 24u
#define CONV1_BAND_TX_BYTES 98496u
#define CONV1_BAND_RX_BYTES 24576u
#define RX_POISON 0xa5u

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

static void set_request(struct asr_projection_exec_request *request,
			unsigned char *tx, unsigned char *rx)
{
	memset(request, 0, sizeof(*request));
	request->tx_ptr = (uintptr_t)tx;
	request->rx_ptr = (uintptr_t)rx;
	request->projection = ASR_PROJECTION_EXEC_CONV1;
	request->tx_bytes = CONV1_BAND_TX_BYTES;
	request->rx_bytes = CONV1_BAND_RX_BYTES;
}

static int buffer_is_poisoned(const unsigned char *buffer, size_t bytes)
{
	size_t i;
	for (i = 0; i < bytes; ++i) {
		if (buffer[i] != RX_POISON)
			return 0;
	}
	return 1;
}

static void report_first_difference(const unsigned char *actual,
				    const unsigned char *expected,
				    size_t bytes)
{
	size_t offset;
	for (offset = 0; offset < bytes; ++offset) {
		if (actual[offset] != expected[offset]) {
			fprintf(stderr, "retry Golden mismatch at byte %zu: got=%02x expected=%02x\n",
				offset, actual[offset], expected[offset]);
			return;
		}
	}
}

int main(int argc, char **argv)
{
	unsigned char *tx = NULL, *golden = NULL, *rx = NULL;
	struct asr_projection_exec_request request;
	uint64_t retry_job_id;
	int device = -1, result = 1, ioctl_result, ioctl_errno;

	if (argc != 3) {
		fprintf(stderr, "usage: %s TX_98496.bin GOLDEN_24576.bin\n", argv[0]);
		return 2;
	}
	tx = malloc(CONV1_BAND_TX_BYTES);
	golden = malloc(CONV1_BAND_RX_BYTES);
	rx = malloc(CONV1_BAND_RX_BYTES);
	if (!tx || !golden || !rx) {
		fputs("allocation failed\n", stderr);
		goto done;
	}
	if (read_exact_file(argv[1], tx, CONV1_BAND_TX_BYTES) ||
	    read_exact_file(argv[2], golden, CONV1_BAND_RX_BYTES))
		goto done;
	device = open("/dev/asr-projection-exec", O_RDWR | O_CLOEXEC);
	if (device < 0) {
		perror("open /dev/asr-projection-exec");
		goto done;
	}

	/* The load-only kernel fault flips the first work's RX trailing guard. */
	memset(rx, RX_POISON, CONV1_BAND_RX_BYTES);
	set_request(&request, tx, rx);
	errno = 0;
	ioctl_result = ioctl(device, ASR_PROJECTION_EXEC_RUN, &request);
	ioctl_errno = errno;
	if (ioctl_result != -1 || ioctl_errno != EIO) {
		fprintf(stderr, "injected guard failure must return EIO: rc/errno=%d/%d\n",
			ioctl_result, ioctl_errno);
		goto done;
	}
	if (request.job_id || request.completed_works) {
		fprintf(stderr, "failed ioctl published job/work counts: job=%" PRIu64
			" works=%u\n", request.job_id, request.completed_works);
		goto done;
	}
	if (!buffer_is_poisoned(rx, CONV1_BAND_RX_BYTES)) {
		fputs("failed ioctl modified userspace RX aggregate\n", stderr);
		goto done;
	}

	/* Retry the same valid request after M5 recovery; only this output may publish. */
	memset(rx, RX_POISON, CONV1_BAND_RX_BYTES);
	set_request(&request, tx, rx);
	errno = 0;
	if (ioctl(device, ASR_PROJECTION_EXEC_RUN, &request) != 0) {
		perror("ASR_PROJECTION_EXEC_RUN Conv1 recovery retry");
		goto done;
	}
	if (!request.job_id || request.projection != ASR_PROJECTION_EXEC_CONV1 ||
	    request.tx_bytes != CONV1_BAND_TX_BYTES ||
	    request.rx_bytes != CONV1_BAND_RX_BYTES ||
	    request.completed_works != CONV1_BAND_WORKS) {
		fprintf(stderr, "retry returned invalid completion: job=%" PRIu64
			" projection=%u tx=%u rx=%u works=%u\n", request.job_id,
			request.projection, request.tx_bytes, request.rx_bytes,
			request.completed_works);
		goto done;
	}
	if (memcmp(rx, golden, CONV1_BAND_RX_BYTES)) {
		report_first_difference(rx, golden, CONV1_BAND_RX_BYTES);
		goto done;
	}
	retry_job_id = request.job_id;
	printf("P7_002_CONV1_GUARD_RECOVERY PASS projection=174 fault_errno=EIO "
	       "failed_job_zero=1 failed_works_zero=1 rx_poison_intact=1 "
	       "retry_job_id=%" PRIu64 " retry_works=24 golden_match=1\n",
	       retry_job_id);
	result = 0;

done:
	if (device >= 0)
		close(device);
	free(rx);
	free(golden);
	free(tx);
	return result;
}
