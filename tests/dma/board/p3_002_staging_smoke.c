#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include "../../../ps/include/asr_uapi.h"

_Static_assert(sizeof(struct asr_staging_header) == 8, "header ABI");
_Static_assert(sizeof(struct asr_staging_caps) == 48, "caps ABI");
_Static_assert(sizeof(struct asr_staging_alloc) == 56, "alloc ABI");
_Static_assert(sizeof(struct asr_staging_release) == 32, "release ABI");
_Static_assert(offsetof(struct asr_staging_caps, pool_bytes) == 16, "caps alignment");
_Static_assert(offsetof(struct asr_staging_caps, used_bytes) == 24, "caps used");
_Static_assert(offsetof(struct asr_staging_caps, max_buffer_bytes) == 32, "caps max");
_Static_assert(offsetof(struct asr_staging_caps, reserved) == 40, "caps reserved");
_Static_assert(offsetof(struct asr_staging_alloc, length_bytes) == 16, "alloc length");
_Static_assert(offsetof(struct asr_staging_alloc, mapped_bytes) == 24, "alloc mapped");
_Static_assert(offsetof(struct asr_staging_alloc, handle) == 32, "alloc handle");
_Static_assert(offsetof(struct asr_staging_alloc, generation) == 40, "alloc generation");
_Static_assert(offsetof(struct asr_staging_alloc, mmap_offset) == 48, "alloc offset");
_Static_assert(offsetof(struct asr_staging_release, handle) == 8, "release handle");
_Static_assert(offsetof(struct asr_staging_release, generation) == 16, "release generation");
_Static_assert(offsetof(struct asr_staging_release, reserved) == 24, "release reserved");
_Static_assert(ASR_STAGING_QUERY == 0xc030b700UL, "query ioctl ABI");
_Static_assert(ASR_STAGING_ALLOC == 0xc038b701UL, "alloc ioctl ABI");
_Static_assert(ASR_STAGING_RELEASE == 0x4020b702UL, "release ioctl ABI");

static int failures;
#define CHECK(c, msg)                                                                                   \
    do {                                                                                                \
        if (!(c)) {                                                                                     \
            fprintf(stderr, "FAIL: %s (errno=%d %s)\n", msg, errno, strerror(errno));                   \
            ++failures;                                                                                 \
        } else {                                                                                        \
            printf("PASS: %s\n", msg);                                                                  \
        }                                                                                               \
    } while (0)
#define INIT(x)                                                                                         \
    do {                                                                                                \
        memset(&(x), 0, sizeof(x));                                                                     \
        (x).header.size = sizeof(x);                                                                    \
        (x).header.version = ASR_STAGING_ABI_VERSION;                                                   \
    } while (0)
static void err_ioctl(int fd, unsigned long cmd, void *arg, int expected, const char *what)
{
    int rc;
    errno = 0;
    rc = ioctl(fd, cmd, arg);
    CHECK(rc == -1 && errno == expected, what);
}
static int query(int fd, struct asr_staging_caps *c)
{
    INIT(*c);
    return ioctl(fd, ASR_STAGING_QUERY, c);
}
static int allocate(int fd, struct asr_staging_alloc *a, uint32_t role, uint64_t length)
{
    INIT(*a);
    a->role = role;
    a->length_bytes = length;
    return ioctl(fd, ASR_STAGING_ALLOC, a);
}
static int release(int fd, const struct asr_staging_alloc *a)
{
    struct asr_staging_release r;
    INIT(r);
    r.handle = a->handle;
    r.generation = a->generation;
    return ioctl(fd, ASR_STAGING_RELEASE, &r);
}
static void badmap(int fd, const struct asr_staging_alloc *a, size_t size, int prot, int flags,
                   int expected, const char *what)
{
    void *p;
    errno = 0;
    p = mmap(NULL, size, prot, flags, fd, (off_t)a->mmap_offset);
    CHECK(p == MAP_FAILED && errno == expected, what);
    if (p != MAP_FAILED)
        (void)munmap(p, size);
}
int main(int argc, char **argv)
{
    int fd, observer;
    long page;
    struct asr_staging_caps cap, before, after;
    struct asr_staging_alloc a, b;
    struct asr_staging_release rel;
    void *map, *ro;
    size_t n;
    uint64_t baseline;
    if (argc == 2 && strcmp(argv[1], "--abi-only") == 0) {
        puts("PASS: staging ABI compile-time checks");
        return 0;
    }
    if (argc != 2) {
        fprintf(stderr, "usage: %s --abi-only | /dev/asr-staging\n", argv[0]);
        return 2;
    }
    fd = open(argv[1], O_RDWR | O_CLOEXEC);
    observer = open(argv[1], O_RDWR | O_CLOEXEC);
    if (fd < 0 || observer < 0) {
        perror("open staging device");
        if (fd >= 0)
            close(fd);
        if (observer >= 0)
            close(observer);
        return 1;
    }
    page = sysconf(_SC_PAGESIZE);
    if (page <= 0 || query(fd, &cap) || query(observer, &before)) {
        perror("query/page size");
        close(fd);
        close(observer);
        return 1;
    }
    CHECK(cap.header.size == sizeof(cap) && cap.header.version == ASR_STAGING_ABI_VERSION &&
              cap.header.flags == 0 && cap.reserved == 0,
          "query ABI fields");
    CHECK(cap.page_shift < 63 && (UINT64_C(1) << cap.page_shift) == (uint64_t)page,
          "reported page size");
    CHECK(cap.used_bytes <= cap.pool_bytes && cap.max_buffer_bytes <= cap.pool_bytes,
          "reported capacity bounds");
    baseline = before.used_bytes;
    INIT(cap);
    cap.header.size--;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query size rejected");
    INIT(cap);
    cap.header.version++;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query version rejected");
    INIT(cap);
    cap.header.flags = 1;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query flags rejected");
    INIT(cap);
    cap.reserved = 1;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query reserved rejected");
    INIT(cap);
    cap.capabilities = 1;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query capabilities output rejected");
    INIT(cap);
    cap.page_shift = 1;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query page shift output rejected");
    INIT(cap);
    cap.pool_bytes = 1;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query pool output rejected");
    INIT(cap);
    cap.used_bytes = 1;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query used output rejected");
    INIT(cap);
    cap.max_buffer_bytes = 1;
    err_ioctl(fd, ASR_STAGING_QUERY, &cap, EINVAL, "query maximum output rejected");
    INIT(a);
    a.role = ASR_STAGING_ROLE_TX;
    a.length_bytes = 1;
    a.reserved = 1;
    err_ioctl(fd, ASR_STAGING_ALLOC, &a, EINVAL, "alloc reserved rejected");
    INIT(a);
    a.role = ASR_STAGING_ROLE_TX;
    a.length_bytes = 1;
    a.mapped_bytes = 1;
    err_ioctl(fd, ASR_STAGING_ALLOC, &a, EINVAL, "alloc mapped output rejected");
    INIT(a);
    a.role = ASR_STAGING_ROLE_TX;
    a.length_bytes = 1;
    a.handle = 1;
    err_ioctl(fd, ASR_STAGING_ALLOC, &a, EINVAL, "alloc handle output rejected");
    INIT(a);
    a.role = ASR_STAGING_ROLE_TX;
    a.length_bytes = 1;
    a.generation = 1;
    err_ioctl(fd, ASR_STAGING_ALLOC, &a, EINVAL, "alloc generation output rejected");
    INIT(a);
    a.role = ASR_STAGING_ROLE_TX;
    a.length_bytes = 1;
    a.mmap_offset = 1;
    err_ioctl(fd, ASR_STAGING_ALLOC, &a, EINVAL, "alloc offset output rejected");
    INIT(a);
    a.role = ASR_STAGING_ROLE_TX;
    err_ioctl(fd, ASR_STAGING_ALLOC, &a, EINVAL, "zero length rejected");
    INIT(a);
    a.role = 0;
    a.length_bytes = 1;
    err_ioctl(fd, ASR_STAGING_ALLOC, &a, EINVAL, "invalid role rejected");
    INIT(rel);
    rel.reserved = 1;
    err_ioctl(fd, ASR_STAGING_RELEASE, &rel, EINVAL, "release reserved rejected");
    err_ioctl(fd, _IO(ASR_STAGING_IOC_MAGIC, 127), NULL, ENOTTY, "unknown ioctl rejected");
    if (before.max_buffer_bytes < SIZE_MAX - (uint64_t)page) {
        INIT(a);
        a.role = ASR_STAGING_ROLE_TX;
        a.length_bytes = before.max_buffer_bytes + 1;
        err_ioctl(fd, ASR_STAGING_ALLOC, &a, ENOSPC, "over-cap allocation rejected");
    }
    if ((before.capabilities & (ASR_STAGING_CAP_COHERENT | ASR_STAGING_CAP_TX_MMAP)) !=
            (ASR_STAGING_CAP_COHERENT | ASR_STAGING_CAP_TX_MMAP) ||
        before.max_buffer_bytes < (uint64_t)page * 2 ||
        before.pool_bytes - before.used_bytes < (uint64_t)page * 2) {
        puts("SKIP: two-page TX mapping prerequisites unavailable");
        close(fd);
        close(observer);
        return failures ? 1 : 0;
    }
    if (allocate(fd, &a, ASR_STAGING_ROLE_TX, (uint64_t)page + 1)) {
        perror("allocate TX");
        close(fd);
        close(observer);
        return 1;
    }
    n = (size_t)page * 2;
    CHECK(a.mapped_bytes == n && a.handle && a.generation && a.mmap_offset % (uint64_t)page == 0,
          "allocation page rounding and identity");
    CHECK(query(observer, &after) == 0 && after.used_bytes == baseline + a.mapped_bytes,
          "observer sees allocation charge");
    INIT(rel);
    rel.handle = a.handle;
    rel.generation = a.generation;
    err_ioctl(observer, ASR_STAGING_RELEASE, &rel, ESTALE, "cross-file release rejected");
    badmap(observer, &a, n, PROT_READ | PROT_WRITE, MAP_SHARED, ESTALE, "cross-file mapping rejected");
    b = a;
    b.mmap_offset = 0;
    badmap(fd, &b, n, PROT_READ | PROT_WRITE, MAP_SHARED, EINVAL, "zero mapping cookie rejected");
    INIT(rel);
    rel.handle = a.handle;
    rel.generation = a.generation ^ UINT64_C(1);
    err_ioctl(fd, ASR_STAGING_RELEASE, &rel, ESTALE, "wrong generation rejected");
    badmap(fd, &a, n, PROT_READ | PROT_WRITE, MAP_PRIVATE, EINVAL, "private mapping rejected");
    badmap(fd, &a, (size_t)page, PROT_READ | PROT_WRITE, MAP_SHARED, EINVAL, "partial mapping rejected");
    badmap(fd, &a, n, PROT_READ | PROT_EXEC, MAP_SHARED, EACCES, "executable mapping rejected");
    map = mmap(NULL, n, PROT_READ | PROT_WRITE, MAP_SHARED, fd, (off_t)a.mmap_offset);
    if (map == MAP_FAILED) {
        perror("TX mmap");
        ++failures;
        (void)release(fd, &a);
        close(fd);
        close(observer);
        return 1;
    }
    const unsigned char *bytes = map;
    size_t first_dirty = 0;
    while (first_dirty < n && bytes[first_dirty] == 0)
        ++first_dirty;
    CHECK(first_dirty == n, "fresh TX payload and rounded tail are zero");
    memset(map, 0xa5, n);
    CHECK(((unsigned char *)map)[0] == 0xa5 && ((unsigned char *)map)[n - 1] == 0xa5,
          "TX mapping read/write");
    errno = 0;
    CHECK(mprotect(map, n, PROT_READ | PROT_EXEC) == -1 && (errno == EACCES || errno == EPERM),
          "mprotect executable rejected");
    errno = 0;
    CHECK(release(fd, &a) == -1 && errno == EBUSY, "mapped release busy");
    CHECK(munmap((char *)map + page, (size_t)page) == 0, "split mapping partial unmap");
    errno = 0;
    CHECK(release(fd, &a) == -1 && errno == EBUSY, "split mapping remains busy");
    CHECK(munmap(map, (size_t)page) == 0, "unmap remaining mapping");
    CHECK(release(fd, &a) == 0, "release unmapped allocation");
    INIT(rel);
    rel.handle = a.handle;
    rel.generation = a.generation;
    err_ioctl(fd, ASR_STAGING_RELEASE, &rel, ESTALE, "stale release rejected");
    badmap(fd, &a, n, PROT_READ | PROT_WRITE, MAP_SHARED, ESTALE, "stale mapping rejected");
    for (uint32_t role = ASR_STAGING_ROLE_RX; role <= ASR_STAGING_ROLE_AGGREGATE; ++role) {
        if (allocate(fd, &b, role, 1) == 0) {
            CHECK(b.mmap_offset == 0, role == ASR_STAGING_ROLE_RX
                                          ? "RX exposes no mapping cookie"
                                          : "aggregate exposes no mapping cookie");
            badmap(fd, &b, (size_t)page, PROT_READ | PROT_WRITE, MAP_SHARED, EINVAL,
                   role == ASR_STAGING_ROLE_RX ? "RX mapping rejected" : "aggregate mapping rejected");
            CHECK(release(fd, &b) == 0, "release non-TX allocation");
        } else {
            perror("allocate non-TX");
            ++failures;
        }
    }
    ro = mmap(NULL, (size_t)page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (ro != MAP_FAILED) {
        struct asr_staging_alloc *r = ro;
        INIT(*r);
        r->role = ASR_STAGING_ROLE_TX;
        r->length_bytes = 1;
        if (mprotect(ro, (size_t)page, PROT_READ) == 0) {
            err_ioctl(fd, ASR_STAGING_ALLOC, r, EFAULT, "read-only output copy rejected");
            CHECK(query(observer, &after) == 0 && after.used_bytes == baseline,
                  "failed output copy rolls back charge");
        } else
            puts("SKIP: read-only output page unavailable");
        (void)munmap(ro, (size_t)page);
    } else
        puts("SKIP: anonymous page unavailable");
    if (allocate(fd, &a, ASR_STAGING_ROLE_TX, 1) == 0) {
        map = mmap(NULL, (size_t)page, PROT_READ | PROT_WRITE, MAP_SHARED, fd, (off_t)a.mmap_offset);
        if (map != MAP_FAILED) {
            ((unsigned char *)map)[0] = 0x5a;
            CHECK(close(fd) == 0, "close owner descriptor");
            fd = -1;
            CHECK(((unsigned char *)map)[0] == 0x5a, "mapping survives descriptor close");
            CHECK(query(observer, &after) == 0 && after.used_bytes == baseline + a.mapped_bytes,
                  "closed descriptor retains mapped charge");
            CHECK(munmap(map, (size_t)page) == 0, "unmap after descriptor close");
            CHECK(query(observer, &after) == 0 && after.used_bytes == baseline,
                  "last unmap releases charge");
        } else {
            perror("lifetime mmap");
            ++failures;
            (void)release(fd, &a);
        }
    } else {
        perror("lifetime allocate");
        ++failures;
    }
    if (fd >= 0)
        close(fd);
    close(observer);
    printf("%s: %d failure(s)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
