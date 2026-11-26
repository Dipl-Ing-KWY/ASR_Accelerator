/* Independent fixed arithmetic checks for the Navigator M5 executor. */
#include "asr_projection_exec_uapi.h"

#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

struct asr_full_replay_record {
    uint32_t block, shape, work, in_bytes, out_bytes;
    uint32_t tx_offset, golden_offset, m0, n0, m_valid, n_valid;
};
#include "asr_projection_full_replay_vectors_generated.h"

static int invoke(int device, unsigned projection, unsigned char *tx, size_t size,
                  unsigned char *rx, uint64_t *last_id)
{
    struct asr_projection_exec_request request = {0};
    request.tx_ptr = (uintptr_t)tx;
    request.rx_ptr = (uintptr_t)rx;
    request.projection = projection;
    request.tx_bytes = size;
    request.rx_bytes = ASR_PROJECTION_EXEC_RX_BYTES;
    if (ioctl(device, ASR_PROJECTION_EXEC_RUN, &request) != 0) {
        perror("ASR_PROJECTION_EXEC_RUN");
        return 1;
    }
    if (request.job_id <= *last_id || request.completed_works != ASR_PROJECTION_EXEC_WORK_COUNT)
        return 1;
    *last_id = request.job_id;
    return 0;
}

static int verify_projection(int device, unsigned projection, const unsigned char *firmware,
                             const struct asr_full_replay_record *records, uint64_t *last_id)
{
    const size_t tx_bytes = records[0].in_bytes;
    const size_t total = tx_bytes * ASR_PROJECTION_EXEC_WORK_COUNT;
    unsigned char output[ASR_PROJECTION_EXEC_RX_BYTES];
    unsigned char *tx = malloc(total);
    unsigned i;
    int failed = 1;
    if (!tx) return 1;
    for (i = 0; i < ASR_PROJECTION_EXEC_WORK_COUNT; ++i) {
        const struct asr_full_replay_record *record = &records[i];
        if (record->block != projection || record->work != i || record->shape != 1 ||
            record->in_bytes != tx_bytes || record->out_bytes != ASR_PROJECTION_EXEC_TILE_BYTES ||
            (size_t)record->tx_offset + tx_bytes > ASR_P4_FULL_REPLAY_FW_BYTES ||
            (size_t)record->golden_offset + record->out_bytes > ASR_P4_FULL_REPLAY_FW_BYTES)
            goto done;
        memcpy(tx + i * tx_bytes, firmware + record->tx_offset, tx_bytes);
    }
    memset(output, 0xa5, sizeof(output));
    {
        struct asr_projection_exec_request malformed = {0};
        malformed.tx_ptr = (uintptr_t)tx;
        malformed.rx_ptr = (uintptr_t)output;
        malformed.projection = projection;
        malformed.tx_bytes = total - 1;
        malformed.rx_bytes = sizeof(output);
        if (ioctl(device, ASR_PROJECTION_EXEC_RUN, &malformed) != -1 || errno != EMSGSIZE ||
            malformed.job_id || malformed.completed_works)
            goto done;
        for (i = 0; i < sizeof(output); ++i)
            if (output[i] != 0xa5) goto done;
    }
    if (invoke(device, projection, tx, total, output, last_id)) goto done;
    for (i = 0; i < ASR_PROJECTION_EXEC_WORK_COUNT; ++i)
        if (memcmp(output + i * ASR_PROJECTION_EXEC_TILE_BYTES,
                   firmware + records[i].golden_offset, ASR_PROJECTION_EXEC_TILE_BYTES))
            goto done;

    /* PARAM is 8 B, followed by each 512 B A tile and 512 B B tile.
       Set A equal to the new Za. Every centered product must then be zero. */
    if ((tx_bytes - 8) % 1024 != 0) goto done;
    for (i = 0; i < ASR_PROJECTION_EXEC_WORK_COUNT; ++i) {
        unsigned char *packet = tx + i * tx_bytes;
        size_t offset;
        packet[0] ^= 0x41;
        for (offset = 8; offset < tx_bytes; offset += 1024)
            memset(packet + offset, packet[0], 512);
    }
    memset(output, 0xa5, sizeof(output));
    if (invoke(device, projection, tx, total, output, last_id)) goto done;
    for (i = 0; i < sizeof(output); ++i)
        if (output[i] != 0) goto done;

    /* Give every row one distinct centered activation at k=0. The reference
       result is one signed product per output element. */
    for (i = 0; i < ASR_PROJECTION_EXEC_WORK_COUNT; ++i) {
        unsigned char *packet = tx + i * tx_bytes;
        size_t offset, row;
        packet[0] = packet[0] == 113 ? 133 : 113;
        for (offset = 8; offset < tx_bytes; offset += 1024)
            memset(packet + offset, packet[0], 512);
        for (row = 0; row < 8; ++row)
            packet[8 + row * 64] = packet[0] + row + 1;
    }
    if (invoke(device, projection, tx, total, output, last_id)) goto done;
    for (i = 0; i < ASR_PROJECTION_EXEC_WORK_COUNT; ++i) {
        const unsigned char *packet = tx + i * tx_bytes;
        size_t row, column;
        for (row = 0; row < 8; ++row) {
            for (column = 0; column < 8; ++column) {
                const unsigned char raw_weight = packet[520 + column];
                const int weight = raw_weight < 128 ? raw_weight : (int)raw_weight - 256;
                const uint32_t expected = (uint32_t)((int)(row + 1) * weight);
                const unsigned char *item = output + i * ASR_PROJECTION_EXEC_TILE_BYTES +
                                            (row * 8 + column) * 4;
                const uint32_t actual = (uint32_t)item[0] | (uint32_t)item[1] << 8 |
                                        (uint32_t)item[2] << 16 | (uint32_t)item[3] << 24;
                if (actual != expected) goto done;
            }
        }
    }
    printf("PASS projection=%u frozen_gold_bytes=%zu dynamic_zero_bytes=%zu dynamic_sparse_bytes=%zu bad_length_rejected=1\n",
           projection, sizeof(output), sizeof(output), sizeof(output));
    failed = 0;
done:
    free(tx);
    return failed;
}

int main(int argc, char **argv)
{
    unsigned char *firmware;
    uint64_t last_id = 0;
    int device, failed;
    FILE *input;
    if (argc != 2) return 2;
    input = fopen(argv[1], "rb");
    if (!input) return 1;
    firmware = malloc(ASR_P4_FULL_REPLAY_FW_BYTES);
    if (!firmware || fread(firmware, 1, ASR_P4_FULL_REPLAY_FW_BYTES, input) !=
        ASR_P4_FULL_REPLAY_FW_BYTES || fgetc(input) != EOF || ferror(input)) {
        fclose(input);
        free(firmware);
        return 1;
    }
    fclose(input);
    device = open("/dev/asr-projection-exec", O_RDWR | O_CLOEXEC);
    if (device < 0) {
        perror("open projection executor");
        free(firmware);
        return 1;
    }
    failed = verify_projection(device, ASR_PROJECTION_EXEC_OUT, firmware,
                               asr_p4_full_out_records, &last_id) ||
             verify_projection(device, ASR_PROJECTION_EXEC_FFN3, firmware,
                               asr_p4_full_ffn3_records, &last_id);
    close(device);
    free(firmware);
    if (failed) fputs("FAIL projection arithmetic check\n", stderr);
    return failed;
}
