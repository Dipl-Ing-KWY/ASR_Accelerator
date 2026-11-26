/* Independent numeric check for one fixed 24-work Conv1 band. */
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
			unsigned char *tx, size_t tx_bytes,
			unsigned char *rx)
{
	memset(request, 0, sizeof(*request));
	request->tx_ptr = (uintptr_t)tx;
	request->rx_ptr = (uintptr_t)rx;
	request->projection = ASR_PROJECTION_EXEC_CONV1;
	request->tx_bytes = (uint32_t)tx_bytes;
	request->rx_bytes = CONV1_BAND_RX_BYTES;
}

int main(int argc, char **argv)
{
	unsigned char *tx = NULL, *golden = NULL, *rx = NULL;
	struct asr_projection_exec_request malformed, request;
	const unsigned long band = 0;
	uint64_t job_id;
	int device = -1, result = 1, ioctl_result;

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

	/* Invalid length must fail before the driver allocates a job/tag or starts DMA. */
	set_request(&malformed, tx, CONV1_BAND_TX_BYTES - 1u, rx);
	errno = 0;
	ioctl_result = ioctl(device, ASR_PROJECTION_EXEC_RUN, &malformed);
	if (ioctl_result != -1 || errno != EMSGSIZE ||
	    malformed.job_id || malformed.completed_works) {
		fprintf(stderr, "invalid length was not rejected cleanly: rc/errno=%d/%d job=%" PRIu64
			" works=%u\n", ioctl_result, errno,
			malformed.job_id, malformed.completed_works);
		goto done;
	}

	memset(rx, 0xa5, CONV1_BAND_RX_BYTES);
	set_request(&request, tx, CONV1_BAND_TX_BYTES, rx);
	if (ioctl(device, ASR_PROJECTION_EXEC_RUN, &request) != 0) {
		perror("ASR_PROJECTION_EXEC_RUN Conv1 band");
		goto done;
	}
	if (!request.job_id || request.projection != ASR_PROJECTION_EXEC_CONV1 ||
	    request.tx_bytes != CONV1_BAND_TX_BYTES || request.rx_bytes != CONV1_BAND_RX_BYTES ||
	    request.completed_works != CONV1_BAND_WORKS) {
		fputs("Conv1 band returned an invalid completion record\n", stderr);
		goto done;
	}
	if (memcmp(rx, golden, CONV1_BAND_RX_BYTES)) {
		size_t offset;
		for (offset = 0; offset < CONV1_BAND_RX_BYTES; ++offset) {
			if (rx[offset] != golden[offset]) {
				fprintf(stderr, "Conv1 band %lu first byte mismatch at %zu: got=%02x expected=%02x\n",
					band, offset, rx[offset], golden[offset]);
				break;
			}
		}
		goto done;
	}
	job_id = request.job_id;
	printf("P7_002_CONV1_BAND PASS projection=174 band=%lu bands=38 job_id=%" PRIu64
	       " works=24 tx_bytes=98496 rx_bytes=24576 golden_match=1 bad_length_rejected=1\n",
	       band, job_id);
	result = 0;

done:
	if (device >= 0)
		close(device);
	free(rx);
	free(golden);
	free(tx);
	return result;
}
