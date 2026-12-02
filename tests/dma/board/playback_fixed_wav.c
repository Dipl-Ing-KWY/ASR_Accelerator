// SPDX-License-Identifier: GPL-2.0
#define _POSIX_C_SOURCE 200809L
#include "asr_audio_tx_uapi.h"

#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

enum { WAV_HEADER = 44, FRAME_BYTES = 4, MAX_BYTES = 480000 * FRAME_BYTES };
#define STATUS_TAG UINT32_C(0xe0000000)
#define STATUS_TERMINAL_MASK UINT32_C(0xf7000000)
#define STATUS_DRAINED UINT32_C(0x04000000)
#define STATUS_STOPPED UINT32_C(0x02000000)
#define STATUS_FRAME_COUNT UINT32_C(0x00ffffff)

static uint32_t get_le(const unsigned char *p, unsigned int bytes)
{
	uint32_t value = 0;
	for (unsigned int i = 0; i < bytes; ++i)
		value |= (uint32_t)p[i] << (i * 8);
	return value;
}

static unsigned char *read_wav(const char *name, uint32_t *length)
{
	unsigned char header[WAV_HEADER];
	unsigned char *data = NULL;
	FILE *file = fopen(name, "rb");
	if (!file)
		return NULL;
	if (fread(header, 1, sizeof(header), file) != sizeof(header) ||
	    memcmp(header, "RIFF", 4) || memcmp(header + 8, "WAVEfmt ", 8) ||
	    get_le(header + 16, 4) != 16 || get_le(header + 20, 2) != 1 ||
	    get_le(header + 22, 2) != 2 || get_le(header + 24, 4) != 48000 ||
	    get_le(header + 28, 4) != 48000 * FRAME_BYTES ||
	    get_le(header + 32, 2) != FRAME_BYTES || get_le(header + 34, 2) != 16 ||
	    memcmp(header + 36, "data", 4))
		goto done;
	*length = get_le(header + 40, 4);
	if (*length == 0 || *length > MAX_BYTES || *length % FRAME_BYTES ||
	    get_le(header + 4, 4) != *length + WAV_HEADER - 8)
		goto done;
	data = malloc(*length);
	if (!data)
		goto done;
	if (fread(data, 1, *length, file) != *length || fgetc(file) != EOF || ferror(file))
		goto reject;
	for (uint32_t i = 0; i < *length; i += 2) {
		int16_t sample = (int16_t)get_le(data + i, 2);
		if (sample < -8192 || sample > 8192)
			goto reject;
	}
	goto done;
reject:
	free(data);
	data = NULL;
done:
	fclose(file);
	return data;
}

static void cancel_signal(int signal_number)
{
	(void)signal_number;
}

int main(int argc, char **argv)
{
	uint32_t length;
	unsigned char *samples;
	long cancel_ms = 0;
	struct timespec begin, end;
	struct asr_audio_tx_status_v1 status;
	ssize_t written;
	int fd, write_error, rc;
	if (argc != 2 && argc != 3) {
		fprintf(stderr, "usage: %s <fixed-stereo.wav> [cancel-ms]\n", argv[0]);
		return 2;
	}
	if (argc == 3) {
		char *rest;
		cancel_ms = strtol(argv[2], &rest, 10);
		if (*rest || cancel_ms <= 0 || cancel_ms > 10000)
			return 2;
	}
	samples = read_wav(argv[1], &length);
	if (!samples) {
		fprintf(stderr, "Expected complete 48 kHz stereo PCM16 fixture within 25%% FS\n");
		return 2;
	}
	fd = open("/dev/asr-playback", O_WRONLY | O_CLOEXEC);
	if (fd < 0) {
		perror("/dev/asr-playback");
		free(samples);
		return 1;
	}
	if (cancel_ms) {
		struct sigaction action = { .sa_handler = cancel_signal };
		struct itimerval timer = { .it_value = {cancel_ms / 1000, cancel_ms % 1000 * 1000} };
		sigemptyset(&action.sa_mask);
		if (sigaction(SIGALRM, &action, NULL) || setitimer(ITIMER_REAL, &timer, NULL)) {
			perror("cancel timer");
			free(samples);
			close(fd);
			return 1;
		}
	}
	clock_gettime(CLOCK_MONOTONIC, &begin);
	written = write(fd, samples, length);
	write_error = written < 0 ? errno : 0;
	clock_gettime(CLOCK_MONOTONIC, &end);
	if (cancel_ms) {
		struct itimerval off = {0};
		setitimer(ITIMER_REAL, &off, NULL);
	}
	free(samples);
	rc = ioctl(fd, PLAYBACK_GET_STATUS, &status);
	close(fd);
	if (rc || status.version != ASR_AUDIO_TX_STATUS_VERSION) {
		fprintf(stderr, "No compatible playback status\n");
		return 1;
	}
	printf("ASR_PLAYBACK elapsed_ms=%.3f write=%zd errno=%d state=%u result=%u "
	       "request=%u sent=%u dma=%u flags=%08x reason=%u\n",
	       (end.tv_sec - begin.tv_sec) * 1000.0 + (end.tv_nsec - begin.tv_nsec) / 1000000.0,
	       written, write_error, status.state, status.result, status.requested_frames,
	       status.sent_frames, status.dma_result, status.hardware_status, status.reason);
	if (status.requested_frames != length / FRAME_BYTES ||
	    (status.hardware_status & STATUS_FRAME_COUNT) != status.sent_frames)
		return 1;
	if (cancel_ms)
		return written < 0 && write_error == EINTR && status.result == ASR_AUDIO_TX_RESULT_CANCELLED &&
		       (status.hardware_status & STATUS_TERMINAL_MASK) == (STATUS_TAG | STATUS_STOPPED) &&
		       status.dma_result == ASR_AUDIO_TX_DMA_SUCCESS &&
		       status.sent_frames > 0 && status.sent_frames < status.requested_frames ? 0 : 1;
	return written == (ssize_t)length && status.result == ASR_AUDIO_TX_RESULT_SUCCESS &&
	       (status.hardware_status & STATUS_TERMINAL_MASK) == (STATUS_TAG | STATUS_DRAINED) &&
	       status.dma_result == ASR_AUDIO_TX_DMA_SUCCESS &&
	       status.sent_frames == length / FRAME_BYTES ? 0 : 1;
}
