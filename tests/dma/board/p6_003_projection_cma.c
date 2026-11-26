/* SPDX-License-Identifier: MIT */
#define _GNU_SOURCE
/*
 * P6-003 coherent-mapping stability probe for the Navigator projection UAPI.
 *
 * Usage: p6-003-projection-cma [DEVICE]
 * Defaults use known-valid P1-006 PARAM headers 72 00 00 00 00 00 00 00
 * (OUT) and 01 00 00 00 00 00 00 00 (FFN3). Payloads are synthetic sparse fixtures:
 * A is Za everywhere except one activation per output row at K=0; B is zero
 * except for signed test weights at K=0. Each ioctl contains all 96 works.
 *
 * This probe reports mapping changes but continues through the planned jobs,
 * so a leak/instability does not prevent later measurements or the fd-reopen
 * check. Mapping records are full /proc/vmallocinfo lines, sorted before exact
 * comparisons. The probe does not interpret global CMA free-page counters.
 */
#include "asr_projection_exec_uapi.h"

#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define PARAM_BYTES 8u
#define FIXTURE_TILE_SIDE 8u
#define FIXTURE_K_LANES 64u
#define A_TILE_BYTES (FIXTURE_TILE_SIDE * FIXTURE_K_LANES)
#define B_TILE_BYTES (FIXTURE_TILE_SIDE * FIXTURE_K_LANES)
#define K_TILE_BYTES (A_TILE_BYTES + B_TILE_BYTES)
#define DEFAULT_ROUNDS 3u
#define DEFAULT_DEVICE "/dev/asr-projection-exec"

struct asr_full_replay_record {
    uint32_t block, shape, work, in_bytes, out_bytes;
    uint32_t tx_offset, golden_offset, m0, n0, m_valid, n_valid;
};
#include "asr_projection_full_replay_vectors_generated.h"

struct mapping_set {
    char **lines;
    size_t count;
};

static int compare_lines(const void *left, const void *right)
{
    const char *const *a = (const char *const *)left;
    const char *const *b = (const char *const *)right;
    return strcmp(*a, *b);
}

static void free_mappings(struct mapping_set *set)
{
    size_t i;
    for (i = 0; i < set->count; ++i)
        free(set->lines[i]);
    free(set->lines);
    set->lines = NULL;
    set->count = 0;
}

static int read_mappings(struct mapping_set *set)
{
    FILE *file = fopen("/proc/vmallocinfo", "r");
    char *line = NULL;
    size_t capacity = 0;
    ssize_t length;
    memset(set, 0, sizeof(*set));
    if (!file) {
        perror("open /proc/vmallocinfo");
        return -1;
    }
    while ((length = getline(&line, &capacity, file)) >= 0) {
        char **grown;
        if (!strstr(line, "dma-coherent"))
            continue;
        grown = (char **)realloc(set->lines, (set->count + 1) * sizeof(*set->lines));
        if (!grown) {
            perror("realloc mapping list");
            free(line);
            fclose(file);
            free_mappings(set);
            return -1;
        }
        set->lines = grown;
        set->lines[set->count] = strdup(line);
        if (!set->lines[set->count]) {
            perror("strdup mapping");
            free(line);
            fclose(file);
            free_mappings(set);
            return -1;
        }
        ++set->count;
    }
    if (ferror(file)) {
        perror("read /proc/vmallocinfo");
        free(line);
        fclose(file);
        free_mappings(set);
        return -1;
    }
    free(line);
    fclose(file);
    if (set->count > 1)
        qsort(set->lines, set->count, sizeof(*set->lines), compare_lines);
    return 0;
}

static int same_mappings(const struct mapping_set *a, const struct mapping_set *b)
{
    size_t i;
    if (a->count != b->count)
        return 0;
    for (i = 0; i < a->count; ++i)
        if (strcmp(a->lines[i], b->lines[i]) != 0)
            return 0;
    return 1;
}

static void print_mappings(const char *label, const struct mapping_set *set)
{
    size_t i;
    printf("MAP_SNAPSHOT %s count=%lu\n", label, (unsigned long)set->count);
    for (i = 0; i < set->count; ++i) {
        fputs("MAP ", stdout);
        fputs(set->lines[i], stdout);
        if (!strchr(set->lines[i], '\n'))
            putchar('\n');
    }
}

static unsigned work_bytes(unsigned projection)
{
    return projection == ASR_PROJECTION_EXEC_OUT ?
           asr_p4_full_out_records[0].in_bytes : asr_p4_full_ffn3_records[0].in_bytes;
}

static int valid_work_table(const struct asr_full_replay_record *records,
                            unsigned count, unsigned projection)
{
    unsigned bytes = work_bytes(projection);
    unsigned i;
    if (count != ASR_PROJECTION_EXEC_WORK_COUNT || bytes <= PARAM_BYTES ||
        (bytes - PARAM_BYTES) % K_TILE_BYTES)
        return 0;
    for (i = 0; i < count; ++i)
        if (records[i].work != i || records[i].block != projection ||
            records[i].in_bytes != bytes ||
            records[i].out_bytes != ASR_PROJECTION_EXEC_TILE_BYTES)
            return 0;
    return 1;
}

static const char *projection_name(unsigned projection)
{
    return projection == ASR_PROJECTION_EXEC_OUT ? "out" : "ffn3";
}

static unsigned char *make_fixture(unsigned projection, const unsigned char param[PARAM_BYTES])
{
    const unsigned bytes = work_bytes(projection);
    const unsigned k_tiles = (bytes - PARAM_BYTES) / K_TILE_BYTES;
    const size_t total = (size_t)bytes * ASR_PROJECTION_EXEC_WORK_COUNT;
    unsigned char *tx = (unsigned char *)malloc(total);
    unsigned work, k, row, col;
    if (!tx)
        return NULL;
    for (work = 0; work < ASR_PROJECTION_EXEC_WORK_COUNT; ++work) {
        unsigned char *packet = tx + (size_t)work * bytes;
        memcpy(packet, param, PARAM_BYTES);
        /* Wire layout is PARAM then interleaved A[512], B[512] K phases. */
        for (k = 0; k < k_tiles; ++k) {
            unsigned char *a = packet + PARAM_BYTES + (size_t)k * K_TILE_BYTES;
            unsigned char *b = a + A_TILE_BYTES;
            memset(a, param[0], A_TILE_BYTES);
            memset(b, 0, B_TILE_BYTES);
        }
        /* Distinct sparse activation per output row at K=0. */
        for (row = 0; row < 8; ++row)
            packet[PARAM_BYTES + row * 64] = (unsigned char)(param[0] + row + 1);
        /* Signed, bounded, distinct first-lane weights for each output col. */
        for (col = 0; col < 8; ++col) {
            int weight = (int)col - 3;
            size_t b_offset = PARAM_BYTES + A_TILE_BYTES;
            packet[b_offset + col] = (unsigned char)(int8_t)weight;
        }
    }
    return tx;
}

static int verify_sparse_output(unsigned projection, const unsigned char *rx)
{
    unsigned work, row, col;
    for (work = 0; work < ASR_PROJECTION_EXEC_WORK_COUNT; ++work) {
        const unsigned char *tile = rx + (size_t)work * ASR_PROJECTION_EXEC_TILE_BYTES;
        for (row = 0; row < 8; ++row) {
            for (col = 0; col < 8; ++col) {
                const int expected = ((int)row + 1) * ((int)col - 3);
                const unsigned char *p = tile + (row * 8 + col) * 4;
                const uint32_t actual = (uint32_t)p[0] | (uint32_t)p[1] << 8 |
                                        (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
                if (actual != (uint32_t)expected) {
                    fprintf(stderr, "ARITHMETIC_FAIL projection=%s work=%u row=%u col=%u expected=%d actual=%d\n",
                            projection_name(projection), work, row, col, expected, (int32_t)actual);
                    return -1;
                }
            }
        }
    }
    return 0;
}

static int run_ioctl(int fd, unsigned projection, const unsigned char *tx,
                     unsigned char *rx, uint64_t *last_job, int *map_changes,
                     int same_fd)
{
    const char *name = projection_name(projection);
    struct mapping_set before, after;
    struct asr_projection_exec_request request;
    int ioctl_ok, stable;
    char label[80];
    if (read_mappings(&before) != 0)
        return -1;
    snprintf(label, sizeof(label), "%s-before-job-%llu", name,
             (unsigned long long)(*last_job + 1));
    print_mappings(label, &before);
    memset(&request, 0, sizeof(request));
    request.tx_ptr = (uintptr_t)tx;
    request.rx_ptr = (uintptr_t)rx;
    request.projection = projection;
    request.tx_bytes = work_bytes(projection) * ASR_PROJECTION_EXEC_WORK_COUNT;
    request.rx_bytes = ASR_PROJECTION_EXEC_RX_BYTES;
    errno = 0;
    ioctl_ok = ioctl(fd, ASR_PROJECTION_EXEC_RUN, &request) == 0;
    if (!ioctl_ok)
        fprintf(stderr, "IOCTL_FAIL projection=%s errno=%d (%s)\n", name, errno, strerror(errno));
    else if (request.job_id <= *last_job ||
             request.completed_works != ASR_PROJECTION_EXEC_WORK_COUNT) {
        fprintf(stderr, "IOCTL_BAD_COMPLETION projection=%s job_id=%llu works=%u\n", name,
                (unsigned long long)request.job_id, request.completed_works);
        ioctl_ok = 0;
    } else {
        *last_job = request.job_id;
    }
    if (read_mappings(&after) != 0) {
        free_mappings(&before);
        return -1;
    }
    snprintf(label, sizeof(label), "%s-after-job-%llu", name,
             (unsigned long long)(*last_job ? *last_job : 0));
    print_mappings(label, &after);
    stable = same_mappings(&before, &after);
    printf("MAP_COMPARE projection=%s job_id=%llu stable=%d same_fd=%d before=%lu after=%lu ioctl_ok=%d\n",
           name, (unsigned long long)request.job_id, stable, same_fd,
           (unsigned long)before.count, (unsigned long)after.count, ioctl_ok);
    if (!stable && same_fd)
        *map_changes = 1;
    free_mappings(&before);
    free_mappings(&after);
    if (ioctl_ok && verify_sparse_output(projection, rx) != 0)
        return 1;
    return ioctl_ok ? 0 : 1;
}

int main(int argc, char **argv)
{
    const unsigned char out_param[PARAM_BYTES] = {0x72, 0, 0, 0, 0, 0, 0, 0};
    const unsigned char ffn3_param[PARAM_BYTES] = {0x01, 0, 0, 0, 0, 0, 0, 0};
    unsigned char *out_tx = NULL, *ffn3_tx = NULL, *rx = NULL;
    unsigned round;
    uint64_t last_job = 0;
    int fd = -1, errors = 0, map_changes = 0;
    if (argc != 1 && argc != 2) {
        fprintf(stderr, "usage: %s [DEVICE]\n", argv[0]);
        return 2;
    }
    if (!valid_work_table(asr_p4_full_out_records, ASR_P4_FULL_OUT_WORK_COUNT,
                         ASR_PROJECTION_EXEC_OUT) ||
        !valid_work_table(asr_p4_full_ffn3_records, ASR_P4_FULL_FFN3_WORK_COUNT,
                         ASR_PROJECTION_EXEC_FFN3)) {
        fputs("fixed projection work-size geometry invalid\n", stderr);
        return 2;
    }
    out_tx = make_fixture(ASR_PROJECTION_EXEC_OUT, out_param);
    ffn3_tx = make_fixture(ASR_PROJECTION_EXEC_FFN3, ffn3_param);
    rx = (unsigned char *)malloc(ASR_PROJECTION_EXEC_RX_BYTES);
    if (!out_tx || !ffn3_tx || !rx) {
        perror("allocate projection buffers");
        errors = 1;
        goto done;
    }
    fd = open(argc == 2 ? argv[1] : DEFAULT_DEVICE, O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        perror("open projection executor");
        errors = 1;
        goto done;
    }
    printf("PROBE_BEGIN out_work_bytes=%u ffn3_work_bytes=%u works=%u rounds=%u\n",
           work_bytes(ASR_PROJECTION_EXEC_OUT), work_bytes(ASR_PROJECTION_EXEC_FFN3),
           ASR_PROJECTION_EXEC_WORK_COUNT, DEFAULT_ROUNDS);
    for (round = 0; round < DEFAULT_ROUNDS; ++round) {
        errors += run_ioctl(fd, ASR_PROJECTION_EXEC_OUT, out_tx, rx, &last_job,
                            &map_changes, round != 0) != 0;
        errors += run_ioctl(fd, ASR_PROJECTION_EXEC_FFN3, ffn3_tx, rx, &last_job, &map_changes, 1) != 0;
    }
    close(fd);
    fd = -1;
    fd = open(argc == 2 ? argv[1] : DEFAULT_DEVICE, O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        perror("reopen projection executor");
        errors = 1;
    } else {
        errors += run_ioctl(fd, ASR_PROJECTION_EXEC_OUT, out_tx, rx, &last_job, &map_changes, 0) != 0;
    }
    printf("PROBE_END completed_job_id=%llu same_fd_map_changes=%d ioctl_or_arithmetic_errors=%d result=%s\n",
           (unsigned long long)last_job, map_changes, errors,
           errors ? "FAIL" : "PASS");
done:
    if (fd >= 0)
        close(fd);
    free(out_tx);
    free(ffn3_tx);
    free(rx);
    return errors ? 1 : 0;
}
