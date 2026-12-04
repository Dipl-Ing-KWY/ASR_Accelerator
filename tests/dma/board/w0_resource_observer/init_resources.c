/* Inert PID 1 for the non-submitting W0 observation boot. */
#define _start unused_smp_diag_start
#include "../w0_smp_diag/init.c"
#undef _start
#include "asr_w0_linux_sha256.h"

enum { NANOSLEEP = 162, FINIT_MODULE = 379 };
static unsigned char buffer[32768];

void *memset(void *dst, int value, __SIZE_TYPE__ count)
{
    volatile unsigned char *p = dst;
    while (count--)
        *p++ = (unsigned char)value;
    return dst;
}

void *memcpy(void *dst, const void *src, __SIZE_TYPE__ count)
{
    volatile unsigned char *p = dst;
    const unsigned char *next = src;
    while (count--)
        *p++ = *next++;
    return dst;
}

static int emit(const void *data, unsigned length)
{
    const unsigned char *next = data;
    long delay[2] = {0, 10000000};
    for (unsigned attempt = 0; length && attempt < 400; ++attempt) {
        unsigned chunk = length > 128 ? 128 : length;
        long count = call(WRITE, 1, (word)next, chunk, 0, 0);
        if (count < 0 && count != -11 && count != -4)
            return 0;
        if (count > 0) {
            next += count;
            length -= count;
        } else {
            (void)call(NANOSLEEP, (word)delay, 0, 0, 0, 0);
        }
    }
    return length == 0;
}

static long read_file(const char *path)
{
    long fd = call(OPEN, (word)path, 0, 0, 0, 0);
    if (fd < 0)
        return -1;
    unsigned used = 0;
    long count = -1;
    while (used < sizeof(buffer)) {
        count = call(READ, fd, (word)(buffer + used), sizeof(buffer) - used, 0, 0);
        if (count <= 0)
            break;
        used += (unsigned)count;
    }
    long closed = call(CLOSE, fd, 0, 0, 0, 0);
    return count == 0 && !closed ? (long)used : -1;
}

static int report_fdt(void)
{
    static const char digits[] = "0123456789abcdef";
    char line[] = "ASR_W0_RESOURCE_FDT_SHA256=                                                                \n";
    unsigned char sha[32];
    long count = read_file("/sys/firmware/fdt");
    if (count < 40)
        return 0;
    asr_w0_linux_sha256(buffer, (unsigned)count, sha);
    for (unsigned i = 0; i < sizeof(sha); ++i) {
        line[27 + 2 * i] = digits[sha[i] >> 4];
        line[28 + 2 * i] = digits[sha[i] & 15];
    }
    return emit(line, sizeof(line) - 1);
}

#define EMIT_LITERAL(line) emit(line, sizeof(line) - 1)

static int observe_resources(void)
{
    if (!report_fdt())
        return 0;
    long fd = call(OPEN, (word)"/w0_resource_observer.ko", 0, 0, 0, 0);
    if (fd < 0)
        return 0;
    long result = call(FINIT_MODULE, fd, (word)"", 0, 0, 0);
    long closed = call(CLOSE, fd, 0, 0, 0, 0);
    if (result || closed)
        return 0;
    fd = call(OPEN, (word)"/sys/class/misc/asr-w0-ffn3/dev", 0, 0, 0, 0);
    if (fd >= 0)
        (void)call(CLOSE, fd, 0, 0, 0, 0);
    if (fd != -2)
        return 0;
    long size = read_file("/proc/iomem");
    return size > 0 && EMIT_LITERAL("ASR_W0_RESOURCE_IOMEM_BEGIN\n") && emit(buffer, (unsigned)size) &&
        EMIT_LITERAL("ASR_W0_RESOURCE_IOMEM_END\nASR_W0_RESOURCE_USER_DONE owner_absent=1\n");
}

__attribute__((noreturn)) void _start(void)
{
    if (!witness() || !observe_resources())
        (void)EMIT_LITERAL("ASR_W0_RESOURCE_BLOCKED\n");
    for (;;)
        (void)call(PAUSE, 0, 0, 0, 0, 0);
}
