#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include "asr_uapi.h"
typedef uint32_t u32;
typedef uint8_t u8;
struct asr_fixed_work { u32 tx_offset, tx_bytes, rx_bytes, m0, n0, m_valid, n_valid; };
struct asr_fixed_projection { u32 projection_id, tx_bytes, rx_bytes, aggregate_bytes; u8 sha256[32]; const struct asr_fixed_work *works; unsigned int work_count; };
#include "asr_kernel_projection_tables.inc"
_Static_assert(sizeof(struct asr_staging_ref) == 16, "ref size");
_Static_assert(offsetof(struct asr_staging_ref, generation) == 8, "ref generation");
_Static_assert(sizeof(struct asr_staging_submit) == 104, "submit size");
_Static_assert(offsetof(struct asr_staging_submit, projection_id) == 8, "projection");
_Static_assert(offsetof(struct asr_staging_submit, reserved) == 12, "reserved");
_Static_assert(offsetof(struct asr_staging_submit, schedule_sha256) == 16, "hash");
_Static_assert(offsetof(struct asr_staging_submit, tx) == 48, "tx");
_Static_assert(offsetof(struct asr_staging_submit, rx) == 64, "rx");
_Static_assert(offsetof(struct asr_staging_submit, aggregate) == 80, "aggregate");
_Static_assert(offsetof(struct asr_staging_submit, token) == 96, "token");
_Static_assert(sizeof(struct asr_staging_discard) == 24, "discard size");
_Static_assert(offsetof(struct asr_staging_discard, token) == 8, "discard token");
_Static_assert(offsetof(struct asr_staging_discard, reserved) == 16, "discard reserved");
_Static_assert(ASR_STAGING_SUBMIT_FIXED == 0xc068b703UL, "submit ioctl");
_Static_assert(ASR_STAGING_DISCARD_FIXED == 0x4018b704UL, "discard ioctl");
#define INIT(x) do { memset(&(x), 0, sizeof(x)); (x).header.size = sizeof(x); (x).header.version = ASR_STAGING_ABI_VERSION; } while (0)
static int failures;
#define CHECK(x, name) do { if (!(x)) { fprintf(stderr, "FAIL %s (errno %d)\n", name, errno); ++failures; } else puts("PASS " name); } while (0)
static int alloc(int fd, struct asr_staging_alloc *a, unsigned role, uint64_t len) { INIT(*a); a->role=role; a->length_bytes=len; return ioctl(fd, ASR_STAGING_ALLOC, a); }
static int release(int fd, const struct asr_staging_alloc *a) { struct asr_staging_release r; INIT(r); r.handle=a->handle; r.generation=a->generation; return ioctl(fd, ASR_STAGING_RELEASE, &r); }
static int query(int fd, struct asr_staging_caps *c) { INIT(*c); return ioctl(fd, ASR_STAGING_QUERY, c); }
static int discard(int fd, uint64_t token) { struct asr_staging_discard d; INIT(d); d.token=token; return ioctl(fd, ASR_STAGING_DISCARD_FIXED, &d); }
static void expected(int fd, struct asr_staging_submit *s, int error, const char *name) { int rc; errno=0; rc=ioctl(fd, ASR_STAGING_SUBMIT_FIXED, s); if (rc != -1 || errno != error) { fprintf(stderr,"FAIL %s rc=%d errno=%d expected=%d\n",name,rc,errno,error); ++failures; } else printf("PASS %s\n",name); }
static void run(int fd, int observer, const struct asr_fixed_projection *p) {
    struct asr_staging_alloc a[3], wrong; struct asr_staging_submit s, bad; struct asr_staging_caps before, after;
    unsigned roles[] = {ASR_STAGING_ROLE_TX, ASR_STAGING_ROLE_RX, ASR_STAGING_ROLE_AGGREGATE};
    uint64_t lengths[] = {p->tx_bytes, p->rx_bytes, p->aggregate_bytes};
    void *map; unsigned i, allocated=0; uint64_t token;
    if (query(observer, &before)) { perror("query"); ++failures; return; }
    if (!(before.capabilities & ASR_STAGING_CAP_FIXED_SUBMIT)) { puts("SKIP fixed submit capability absent"); return; }
    for (i=0; i<3; ++i) { if (alloc(fd,&a[i],roles[i],lengths[i])) { perror("allocate"); ++failures; goto done; } ++allocated; }
    map=mmap(NULL,(size_t)a[0].mapped_bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,(off_t)a[0].mmap_offset);
    if (map == MAP_FAILED) { perror("mmap"); ++failures; goto done; }
    memset(map,0,(size_t)a[0].mapped_bytes);
    INIT(s); s.projection_id=p->projection_id; memcpy(s.schedule_sha256,p->sha256,32);
    s.tx.handle=a[0].handle; s.tx.generation=a[0].generation; s.rx.handle=a[1].handle; s.rx.generation=a[1].generation; s.aggregate.handle=a[2].handle; s.aggregate.generation=a[2].generation;
    expected(fd,&s,EBUSY,"mapped TX rejected");
    CHECK(munmap(map,(size_t)a[0].mapped_bytes)==0,"unmap TX");
    bad=s; bad.schedule_sha256[0]^=1; expected(fd,&bad,EINVAL,"wrong schedule rejected");
    bad=s; bad.projection_id=0; expected(fd,&bad,EINVAL,"wrong projection rejected");
    bad=s; bad.tx.generation^=1; expected(fd,&bad,ESTALE,"stale generation rejected");
    bad=s; bad.tx=s.rx; expected(fd,&bad,EINVAL,"wrong role rejected");
    if (alloc(fd,&wrong,ASR_STAGING_ROLE_RX,(uint64_t)p->rx_bytes+1)==0) {
        bad=s; bad.rx.handle=wrong.handle; bad.rx.generation=wrong.generation;
        expected(fd,&bad,EINVAL,"nonexact logical allocation rejected");
        CHECK(release(fd,&wrong)==0,"release nonexact allocation");
    } else { perror("allocate nonexact RX"); ++failures; }
    map=mmap(NULL,(size_t)a[0].mapped_bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,(off_t)a[0].mmap_offset);
    if (map == MAP_FAILED) { perror("mmap PARAM"); ++failures; goto done; }
    ((unsigned char *)map)[p->works[0].tx_offset+1]=1;
    CHECK(munmap(map,(size_t)a[0].mapped_bytes)==0,"unmap invalid PARAM");
    expected(fd,&s,EINVAL,"PARAM high byte rejected");
    CHECK(query(observer,&after)==0 && after.used_bytes==before.used_bytes+a[0].mapped_bytes+a[1].mapped_bytes+a[2].mapped_bytes,"invalid PARAM snapshot rolled back");
    map=mmap(NULL,(size_t)a[0].mapped_bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,(off_t)a[0].mmap_offset);
    if (map == MAP_FAILED) { perror("mmap Za"); ++failures; goto done; }
    ((unsigned char *)map)[p->works[0].tx_offset+1]=0;
    if (p->work_count>1) ((unsigned char *)map)[p->works[1].tx_offset]=1;
    CHECK(munmap(map,(size_t)a[0].mapped_bytes)==0,"unmap inconsistent Za");
    if (p->work_count>1) expected(fd,&s,EINVAL,"inconsistent Za rejected");
    map=mmap(NULL,(size_t)a[0].mapped_bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,(off_t)a[0].mmap_offset);
    if (map == MAP_FAILED) { perror("mmap restore"); ++failures; goto done; }
    if (p->work_count>1) ((unsigned char *)map)[p->works[1].tx_offset]=0;
    CHECK(munmap(map,(size_t)a[0].mapped_bytes)==0,"restore valid PARAM");
    if (ioctl(fd,ASR_STAGING_SUBMIT_FIXED,&s)) { perror("submit"); ++failures; goto done; }
    token=s.token; CHECK(token!=0,"accepted nonzero token");
    CHECK(query(observer,&after)==0 && after.used_bytes==before.used_bytes+a[0].mapped_bytes+a[1].mapped_bytes+a[2].mapped_bytes+a[0].mapped_bytes,"snapshot charged to pool");
    for (i=0;i<3;++i) { errno=0; CHECK(release(fd,&a[i])==-1 && errno==EBUSY,"pinned release rejected"); }
    bad=s; bad.token=0; expected(fd,&bad,EBUSY,"device slot busy");
    errno=0; CHECK(discard(observer,token)==-1 && errno==ESTALE,"cross-owner discard rejected");
    errno=0; CHECK(discard(fd,token+1)==-1 && errno==ESTALE,"wrong token rejected");
    CHECK(discard(fd,token)==0,"discard accepted");
    errno=0; CHECK(discard(fd,token)==-1 && errno==ESTALE,"stale token rejected");
    CHECK(query(observer,&after)==0 && after.used_bytes==before.used_bytes+a[0].mapped_bytes+a[1].mapped_bytes+a[2].mapped_bytes,"snapshot charge returned");
done:
    while (allocated) { --allocated; CHECK(release(fd,&a[allocated])==0,"release buffer"); }
    CHECK(query(observer,&after)==0 && after.used_bytes==before.used_bytes,"allocation charges returned");
}
int main(int argc, char **argv) {
    int fd, observer; unsigned i;
    if (argc==2 && !strcmp(argv[1],"--abi-only")) { puts("PASS fixed-submit ABI compile-time checks"); return 0; }
    if (argc!=2) { fprintf(stderr,"usage: %s --abi-only | /dev/asr-staging\n",argv[0]); return 2; }
    fd=open(argv[1],O_RDWR|O_CLOEXEC); observer=open(argv[1],O_RDWR|O_CLOEXEC);
    if (fd<0 || observer<0) { perror("open"); if (fd>=0) close(fd); if (observer>=0) close(observer); return 1; }
    for (i=0;i<sizeof(asr_fixed_projections)/sizeof(asr_fixed_projections[0]);++i) run(fd,observer,&asr_fixed_projections[i]);
    close(fd); close(observer); return failures ? 1 : 0;
}
