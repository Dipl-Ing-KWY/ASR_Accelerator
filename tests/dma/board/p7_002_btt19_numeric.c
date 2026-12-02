/* SPDX-License-Identifier: Apache-2.0 */
/* Use the independent U0a compact TX and tile-major INT32 Golden. */
#include "asr_btt19_groups_generated.h"
#include "asr_projection_exec_uapi.h"

#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static int read_fixture(const char *path, unsigned char *data, size_t bytes)
{
    FILE *f = fopen(path, "rb");
    int ok;

    if (!f) {
        perror(path);
        return -1;
    }
    ok = fread(data, 1, bytes, f) == bytes && fgetc(f) == EOF && !ferror(f);
    fclose(f);
    return ok ? 0 : -1;
}

static int check_projection(int fd, const struct asr_btt19_group_record *groups,
                            const unsigned char *tx, const unsigned char *gold,
                            uint64_t *last_job)
{
    unsigned char rx[ASR_PROJECTION_EXEC_RX_BYTES];
    unsigned char cancel = 0;
    struct asr_projection_exec_u3_request req = {
        .run = {
            .tx_ptr = (uintptr_t)tx,
            .rx_ptr = (uintptr_t)rx,
            .projection = groups[0].block_id,
            .tx_bytes = groups[0].tx_bytes + groups[1].tx_bytes,
            .rx_bytes = sizeof(rx),
        },
        .cancel_ptr = (uintptr_t)&cancel,
    };

    if (ioctl(fd, ASR_PROJECTION_EXEC_U3_RUN, &req)) {
        perror("ASR_PROJECTION_EXEC_U3_RUN");
        return -1;
    }
    if (req.run.job_id <= *last_job ||
        req.run.completed_works != 2 * ASR_BTT19_LEAF_COUNT ||
        memcmp(rx, gold, sizeof(rx))) {
        fprintf(stderr, "BTT19 projection %u completion or INT32 mismatch\n", req.run.projection);
        return -1;
    }
    *last_job = req.run.job_id;
    printf("PASS projection=%u groups=2 works=%u tx=%u rx=%zu\n", req.run.projection,
           req.run.completed_works, req.run.tx_bytes, sizeof(rx));
    return 0;
}

int main(int argc, char **argv)
{
    const size_t out_bytes = asr_btt19_groups[0].tx_bytes + asr_btt19_groups[1].tx_bytes;
    const size_t tx_bytes = out_bytes + asr_btt19_groups[2].tx_bytes + asr_btt19_groups[3].tx_bytes;
    const size_t node_rx_bytes = ASR_PROJECTION_EXEC_RX_BYTES;
    unsigned char *tx, *gold;
    uint64_t last_job = 0;
    int fd, result = 1;

    if (argc != 3) {
        fprintf(stderr, "usage: %s <compact-tx.bin> <tile-major-int32-golden.bin>\n", argv[0]);
        return 2;
    }
    tx = malloc(tx_bytes);
    gold = malloc(2 * node_rx_bytes);
    if (!tx || !gold || read_fixture(argv[1], tx, tx_bytes) ||
        read_fixture(argv[2], gold, 2 * node_rx_bytes))
        goto out;
    fd = open("/dev/asr-projection-exec", O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        perror("open projection executor");
        goto out;
    }
    result = !!(check_projection(fd, &asr_btt19_groups[0], tx, gold, &last_job) ||
                check_projection(fd, &asr_btt19_groups[2], tx + out_bytes, gold + node_rx_bytes, &last_job));
    close(fd);
out:
    free(tx);
    free(gold);
    return result;
}
