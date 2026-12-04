/* Inert until a live owner exists and the operator confirms one FFN3 job. */
#define _start unused_smp_diag_start
#include "../w0_smp_diag/init.c"
#undef _start

enum { EXIT = 1, FORK = 2, EXECVE = 11, IOCTL = 54, WAIT4 = 114, POLL = 168 };

static int confirmed_once(void)
{
    static const char token[] = "RUN W0 FFN3 ONCE\n";
    static const char ready[] = "ASR_W0_ONE_AWAIT_CONFIRM type RUN W0 FFN3 ONCE\n";
    struct { int fd; short events, revents; } terminal = {0, 1, 0};
    char input[sizeof(token)];

    /* Discard stale input, then wait once for a line on the inherited console. */
    if (call(IOCTL, 0, 0x540b, 0, 0, 0) ||
        call(WRITE, 1, (word)ready, sizeof(ready) - 1, 0, 0) != sizeof(ready) - 1 ||
        call(POLL, (word)&terminal, 1, 120000, 0, 0) != 1 || terminal.revents != 1 ||
        call(READ, 0, (word)input, sizeof(input), 0, 0) != sizeof(token) - 1)
        return 0;
    for (unsigned i = 0; i < sizeof(token) - 1; ++i)
        if (input[i] != token[i])
            return 0;
    return 1;
}

static int run_one_job(void)
{
    static const char owner[] = "/sys/class/misc/asr-w0-ffn3/dev";
    static const char *const args[] = {
        "/w0-ffn3-one", "--experimental", "/p2.a.bin", "/p2.b.bin", "/p2.c.i32le", 0,
    };
    static const char *const environment[] = {0};
    if (!witness() || call(MOUNT, (word)"devtmpfs", (word)"/dev", (word)"devtmpfs", 10, 0))
        return 0;
    long fd = call(OPEN, (word)owner, 0, 0, 0, 0);
    if (fd < 0 || call(CLOSE, fd, 0, 0, 0, 0) || !confirmed_once())
        return 0;
    long child = call(FORK, 0, 0, 0, 0, 0);
    if (child == 0) {
        (void)call(EXECVE, (word)args[0], (word)args, (word)environment, 0, 0);
        (void)call(EXIT, 127, 0, 0, 0, 0);
    }
    int status = -1;
    return child > 0 && call(WAIT4, child, (word)&status, 0, 0, 0) == child && status == 0;
}

#ifndef W0_SMP_DIAG_HOST_TEST
__attribute__((noreturn)) void _start(void)
{
    static const char complete[] = "ASR_W0_ONE_CHILD_EXIT_0\n";
    static const char failed[] = "ASR_W0_ONE_STOPPED no_retry\n";
    if (run_one_job())
        (void)call(WRITE, 1, (word)complete, sizeof(complete) - 1, 0, 0);
    else
        (void)call(WRITE, 1, (word)failed, sizeof(failed) - 1, 0, 0);
    for (;;)
        (void)call(PAUSE, 0, 0, 0, 0, 0);
}
#endif
