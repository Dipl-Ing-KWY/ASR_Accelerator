/* Replay the frozen input through the normal ARM32 projection ioctl. */
#define _POSIX_C_SOURCE 200809L
#include "asr_projection_exec_uapi.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

struct asr_full_replay_record {
    uint32_t block, shape, work, in_len, out_len, tx_offset, golden_offset;
    uint32_t m0, n0, m_valid, n_valid, cache_cmd, job_last;
};
#include "asr_projection_full_replay_vectors_generated.h"

static uint64_t ns(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now)) { perror("clock_gettime"); exit(1); }
    return (uint64_t)now.tv_sec * 1000000000u + (uint64_t)now.tv_nsec;
}

static int run(int fd, const uint8_t *firmware, const struct asr_full_replay_record *rows,
               uint32_t projection, uint64_t *last_job)
{
    const unsigned works = 24;
    const unsigned tile_bytes = 1024;
    uint8_t output[ASR_PROJECTION_EXEC_RX_BYTES];
    unsigned bytes = 0;
    for (unsigned i = 0; i < works; ++i) {
        if (rows[i].block != projection || rows[i].work != i ||
            rows[i].tx_offset > ASR_P4_FULL_REPLAY_FW_BYTES ||
            rows[i].in_len > ASR_P4_FULL_REPLAY_FW_BYTES - rows[i].tx_offset ||
            rows[i].out_len != tile_bytes ||
            rows[i].golden_offset > ASR_P4_FULL_REPLAY_FW_BYTES - tile_bytes)
            return 1;
        bytes += rows[i].in_len;
    }
    uint8_t *pack = malloc(bytes);
    if (!pack) return 1;
    size_t offset = 0;
    for (unsigned i = 0; i < works; ++i) {
        memcpy(pack + offset, firmware + rows[i].tx_offset, rows[i].in_len);
        offset += rows[i].in_len;
    }
    struct asr_projection_exec_request arg = {
        .tx_ptr = (uintptr_t)pack, .rx_ptr = (uintptr_t)output,
        .tx_bytes = bytes - 1, .rx_bytes = sizeof(output), .projection = projection,
    };
    memset(output, 0xa5, sizeof(output));
    if (ioctl(fd, ASR_PROJECTION_EXEC_RUN, &arg) != -1 || errno != EMSGSIZE ||
        arg.completed_works || arg.job_id)
        goto fail;
    for (size_t i = 0; i < sizeof(output); ++i) {
        if (output[i] != 0xa5) goto fail;
    }
    arg.tx_bytes = bytes;
    uint64_t start = ns();
    int rc = ioctl(fd, ASR_PROJECTION_EXEC_RUN, &arg);
    uint64_t elapsed = ns() - start;
    if (rc) { perror("ASR_PROJECTION_EXEC_RUN"); goto fail; }
    if (arg.completed_works != works || arg.job_id <= *last_job ||
        arg.rx_bytes != sizeof(output) || arg.tx_bytes != bytes)
        goto fail;
    for (unsigned i = 0; i < works; ++i) {
        if (memcmp(output + i * tile_bytes, firmware + rows[i].golden_offset, tile_bytes))
            goto fail;
    }
    *last_job = arg.job_id;
    printf("PASS projection=%u works=%u tx=%u rx=%zu job_id=%" PRIu64 " ioctl_ns=%" PRIu64 " bad_length=1\n",
           projection, works, bytes, sizeof(output), (uint64_t)arg.job_id, elapsed);
    free(pack);
    return 0;
fail:
    free(pack);
    return 1;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    FILE *input = fopen(argv[1], "rb");
    uint8_t *firmware = malloc(ASR_P4_FULL_REPLAY_FW_BYTES);
    if (!input || !firmware) return 1;
    if (fread(firmware, 1, ASR_P4_FULL_REPLAY_FW_BYTES, input) != ASR_P4_FULL_REPLAY_FW_BYTES ||
        fgetc(input) != EOF || ferror(input) || fclose(input))
        return 1;
    int fd = open("/dev/asr-projection-exec", O_RDWR | O_CLOEXEC);
    if (fd < 0) { perror("open projection executor"); return 1; }
    uint64_t last_job = 0;
    int rc = run(fd, firmware, asr_p4_full_out_records, ASR_PROJECTION_EXEC_OUT, &last_job) ||
             run(fd, firmware, asr_p4_full_ffn3_records, ASR_PROJECTION_EXEC_FFN3, &last_job);
    if (close(fd)) rc = 1;
    free(firmware);
    return rc;
}
