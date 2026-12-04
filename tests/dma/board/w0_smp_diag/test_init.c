#include <assert.h>
#include <stdio.h>
#include <string.h>

#define W0_SMP_DIAG_HOST_TEST
#include "init.c"

enum fault { OK, WRONG_CMDLINE, CPU1_UNAVAILABLE, WRONG_CPU, LATE_OFFLINE, SHORT_CONSOLE };
static enum fault fault;
static unsigned mask, online_reads, samples[2], writes;
static const char *path;
static char output[512];

long call(long nr, word a, word b, word c, word d, word e)
{
    unsigned seen;
    switch (nr) {
    case FCNTL:
        assert(a == 1 && (b == 3 || (b == 4 && (c & NONBLOCK))));
        return 0;
    case MOUNT:
        assert(d == READ_ONLY_NOEXEC && e == 0);
        assert((!strcmp((const char *)a, "proc") && !strcmp((const char *)b, "/proc")) ||
               (!strcmp((const char *)a, "sysfs") && !strcmp((const char *)b, "/sys")));
        assert(!strcmp((const char *)a, (const char *)c));
        return 0;
    case OPEN:
        path = (const char *)a;
        assert(b == 0 && (!strcmp(path, "/proc/cmdline") ||
                         !strcmp(path, "/sys/devices/system/cpu/online")));
        return 3;
    case READ: {
        assert(a == 3);
        const char *text;
        if (!strcmp(path, "/proc/cmdline"))
            text = fault == WRONG_CMDLINE ? "nosmp\n" : "console=ttyPS0,115200 earlycon rdinit=/init ip=off\n";
        else
            text = ++online_reads == 2 && fault == LATE_OFFLINE ? "0\n" : "0-1\n";
        assert((size_t)c > strlen(text));
        memcpy((void *)b, text, strlen(text));
        return (long)strlen(text);
    }
    case CLOSE:
        assert(a == 3);
        return 0;
    case SET_AFFINITY:
        assert(a == 0 && b == sizeof(mask));
        mask = *(const unsigned *)c;
        assert(mask >= 1 && mask <= 3);
        return mask == 2 && fault == CPU1_UNAVAILABLE ? -1 : 0;
    case GET_AFFINITY:
        assert(a == 0 && b == sizeof(mask));
        *(unsigned *)c = mask;
        return (long)sizeof(mask);
    case GET_CPU:
        assert(mask == 1 || mask == 2);
        seen = mask - 1;
        ++samples[seen];
        *(unsigned *)a = fault == WRONG_CPU && seen == 1 ? 0 : seen;
        return 0;
    case WRITE:
        assert(a == 1 && c > 0 && (size_t)c < sizeof(output) && ++writes == 1);
        if (fault == SHORT_CONSOLE)
            --c;
        memcpy(output, (const void *)b, (size_t)c);
        output[c] = 0;
        return (long)c;
    default:
        assert(0);
        return -1;
    }
}

int main(void)
{
    for (fault = OK; fault <= SHORT_CONSOLE; ++fault) {
        writes = online_reads = samples[0] = samples[1] = mask = 0;
        memset(output, 0, sizeof(output));
        assert(witness() == (fault == OK));
        assert(writes == 1);
        if (fault == OK) {
            assert(samples[0] == 4096 && samples[1] == 4096 && mask == 3 && online_reads == 2);
            assert(strstr(output, "observed=0 iterations=4096"));
            assert(strstr(output, "observed=1 iterations=4096"));
            assert(strstr(output, "ASR_SMP_DIAG_DONE online=0-1\n"));
        } else {
            assert(!strstr(output, "ASR_SMP_DIAG_DONE online=0-1\n"));
        }
    }
    puts("PASS 6 PID1 cases (two-core, cmdline, affinity, CPU mismatch, late offline, console short write)");
    return 0;
}
