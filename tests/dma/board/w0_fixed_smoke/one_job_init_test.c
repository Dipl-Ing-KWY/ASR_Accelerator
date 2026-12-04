#include <assert.h>
#include <stdio.h>
#include <string.h>

#define W0_SMP_DIAG_HOST_TEST
#include "one_job_init.c"

enum fault { OK, WRONG_BOOT, NO_OWNER, FLUSH_FAIL, TIMEOUT, WRONG_TOKEN,
             TRAILING_INPUT, CHILD_ERROR, EXEC_FAIL };
static enum fault fault;
static const char *path;
static unsigned mask, forks, polls, execs;

long call(long nr, word a, word b, word c, word d, word e)
{
    (void)e;
    switch (nr) {
    case FCNTL: case MOUNT: case CLOSE:
        return 0;
    case OPEN:
        path = (const char *)a;
        return fault == NO_OWNER && strstr(path, "/misc/asr-w0-ffn3/") ? -2 : 3;
    case READ: {
        const char *text;
        if (a == 0)
            text = fault == WRONG_TOKEN ? "BAD W0 FFN3 ONCE\n" :
                fault == TRAILING_INPUT ? "RUN W0 FFN3 ONCE\n!" : "RUN W0 FFN3 ONCE\n";
        else if (strstr(path, "cmdline"))
            text = fault == WRONG_BOOT ? "nosmp\n" : "console=ttyPS0,115200 earlycon rdinit=/init ip=off\n";
        else
            text = "0-1\n";
        assert(strlen(text) <= (unsigned)c);
        memcpy((void *)b, text, strlen(text));
        return (long)strlen(text);
    }
    case WRITE:
        return c;
    case SET_AFFINITY:
        mask = *(unsigned *)c;
        return 0;
    case GET_AFFINITY:
        *(unsigned *)c = mask;
        return sizeof(mask);
    case GET_CPU:
        *(unsigned *)a = mask - 1;
        return 0;
    case IOCTL:
        assert(a == 0 && b == 0x540b && c == 0);
        return fault == FLUSH_FAIL ? -1 : 0;
    case POLL: {
        struct { int fd; short events, revents; } *terminal = (void *)a;
        assert(b == 1 && c == 120000 && terminal->fd == 0 && terminal->events == 1);
        ++polls;
        terminal->revents = 1;
        return fault == TIMEOUT ? 0 : 1;
    }
    case FORK:
        ++forks;
        return fault == EXEC_FAIL ? 0 : 29;
    case EXECVE: {
        ++execs;
        const char *const *args = (void *)b;
        assert(!strcmp((const char *)a, "/w0-ffn3-one") && !strcmp(args[1], "--experimental"));
        assert(!strcmp(args[2], "/p2.a.bin") && !strcmp(args[3], "/p2.b.bin") &&
               !strcmp(args[4], "/p2.c.i32le") && !args[5] && !*(const char *const *)c);
        return -1;
    }
    case EXIT:
        assert(a == 127);
        return -1;
    case WAIT4:
        assert(a == 29 && c == 0 && d == 0);
        *(int *)b = fault == CHILD_ERROR ? 0x100 : 0;
        return 29;
    default:
        assert(0);
        return -1;
    }
}

int main(void)
{
    for (fault = OK; fault <= EXEC_FAIL; ++fault) {
        forks = polls = execs = 0;
        assert(run_one_job() == (fault == OK));
        assert(forks == (unsigned)(fault == OK || fault == CHILD_ERROR || fault == EXEC_FAIL));
        assert(polls <= 1 && execs == (unsigned)(fault == EXEC_FAIL));
    }
    puts("PASS 9 one-shot PID1 cases: confirmation, owner, timeout, malformed input, child and exec failures");
    return 0;
}
