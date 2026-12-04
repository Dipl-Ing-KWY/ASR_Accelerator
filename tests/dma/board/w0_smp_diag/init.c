/* Freestanding ARM Linux EABI PID 1 for the fixed, no-media SMP review. */
enum {
    READ = 3, WRITE = 4, OPEN = 5, CLOSE = 6, MOUNT = 21, PAUSE = 29,
    FCNTL = 55, SET_AFFINITY = 241, GET_AFFINITY = 242, GET_CPU = 345,
    READ_ONLY_NOEXEC = 15, NONBLOCK = 0x800, SAMPLES = 4096,
};
typedef __INTPTR_TYPE__ word;

#ifdef W0_SMP_DIAG_HOST_TEST
extern long call(long, word, word, word, word, word);
#else
static long call(long nr, long a, long b, long c, long d, long e)
{
    register long r0 asm("r0") = a;
    register long r1 asm("r1") = b;
    register long r2 asm("r2") = c;
    register long r3 asm("r3") = d;
    register long r4 asm("r4") = e;
    register long r7 asm("r7") = nr;
    asm volatile("svc 0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r7) : "memory", "cc");
    return r0;
}
#endif

static int read_exact(const char *path, const char *expected, unsigned length)
{
    char text[96];
    long fd = call(OPEN, (word)path, 0, 0, 0, 0);
    if (fd < 0)
        return 0;
    long count = call(READ, fd, (word)text, sizeof(text), 0, 0);
    long closed = call(CLOSE, fd, 0, 0, 0, 0);
    if (closed || count != (long)length)
        return 0;
    for (unsigned index = 0; index < length; ++index)
        if (text[index] != expected[index])
            return 0;
    return 1;
}

static int sample(unsigned cpu)
{
    unsigned mask = 1u << cpu;
    unsigned actual = 0;
    if (call(SET_AFFINITY, 0, sizeof(mask), (word)&mask, 0, 0) != 0 ||
        call(GET_AFFINITY, 0, sizeof(actual), (word)&actual, 0, 0) != (long)sizeof(actual) || actual != mask)
        return 0;
    for (unsigned i = 0; i < SAMPLES; ++i) {
        unsigned seen = ~0u;
        if (call(GET_CPU, (word)&seen, 0, 0, 0, 0) != 0 || seen != cpu)
            return 0;
    }
    return 1;
}

static int witness(void)
{
    static const char cmdline[] = "console=ttyPS0,115200 earlycon rdinit=/init ip=off\n";
    static const char success[] = "ASR_SMP_DIAG_BEGIN v=1\n"
                           "CMDLINE=console=ttyPS0,115200 earlycon rdinit=/init ip=off\n"
                           "CPU_ONLINE=0-1\n"
                           "CPU_AFFINITY cpu=0 observed=0 iterations=4096\n"
                           "CPU_AFFINITY cpu=1 observed=1 iterations=4096\n"
                           "ASR_SMP_DIAG_DONE online=0-1\n";
    static const char failed[] = "ASR_SMP_DIAG_BLOCKED\n";
    unsigned both = 3;
    long flags = call(FCNTL, 1, 3, 0, 0, 0);
    if (flags < 0 || call(FCNTL, 1, 4, flags | NONBLOCK, 0, 0) != 0)
        return 0;

    int passed = call(MOUNT, (word)"proc", (word)"/proc", (word)"proc", READ_ONLY_NOEXEC, 0) == 0 &&
                 call(MOUNT, (word)"sysfs", (word)"/sys", (word)"sysfs", READ_ONLY_NOEXEC, 0) == 0 &&
                 read_exact("/proc/cmdline", cmdline, sizeof(cmdline) - 1) &&
                 read_exact("/sys/devices/system/cpu/online", "0-1\n", 4) &&
                 sample(0) && sample(1) &&
                 call(SET_AFFINITY, 0, sizeof(both), (word)&both, 0, 0) == 0 &&
                 read_exact("/sys/devices/system/cpu/online", "0-1\n", 4);
    if (!passed) {
        (void)call(WRITE, 1, (word)failed, sizeof(failed) - 1, 0, 0);
        return 0;
    }
    return call(WRITE, 1, (word)success, sizeof(success) - 1, 0, 0) == (long)sizeof(success) - 1;
}

#ifndef W0_SMP_DIAG_HOST_TEST
__attribute__((noreturn)) void _start(void)
{
    (void)witness();
    for (;;)
        (void)call(PAUSE, 0, 0, 0, 0, 0);
}
#endif
