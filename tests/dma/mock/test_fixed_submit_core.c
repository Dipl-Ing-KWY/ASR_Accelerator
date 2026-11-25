/* Host-only test of the actual fixed-submit core with stubbed kernel services.
 * This does not test Linux locking, coherent DMA, VM or device behavior. */
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "asr_uapi.h"
#define ASR_STAGING_INTERNAL_H
#define __user
#define GFP_KERNEL 0
#define U64_MAX UINT64_MAX
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
typedef uint64_t dma_addr_t;
struct asr_fixed_job;
struct asr_staging { int lock; void *dma_dev; u64 pool_bytes, used_bytes, max_buffer_bytes; bool removed; struct asr_fixed_job *job; u64 next_token; };
struct asr_buffer { void *cpu; size_t bytes; u64 logical_bytes; unsigned pins; u64 maps; u32 role; };
struct xarray { struct asr_buffer *slots[4]; };
struct asr_file { struct asr_staging *stage; struct xarray buffers; };
static void mutex_lock(int *l) { assert(*l==0); *l=1; }
static void mutex_unlock(int *l) { assert(*l==1); *l=0; }
static void *xa_load(struct xarray *a, unsigned long id) { return id < 4 ? a->slots[id] : NULL; }
static void *kzalloc(size_t n, int flags) { (void)flags; return calloc(1,n); }
static void kfree(void *p) { free(p); }
static void *dma_alloc_coherent(void *dev, size_t n, dma_addr_t *dma, int flags) { (void)dev; (void)flags; *dma=1; return malloc(n); }
static void dma_free_coherent(void *dev, size_t n, void *p, dma_addr_t dma) { (void)dev; (void)n; (void)dma; free(p); }
static int copy_failure, pending_check, inject_remove;
static struct asr_file *copy_owner;
static long asr_discard_fixed_locked(struct asr_file *, const struct asr_staging_discard *);
static unsigned long copy_to_user(void *dst, const void *src, size_t n) {
    const struct asr_staging_submit *req=src;
    struct asr_staging_discard d={0}; d.token=req->token;
    assert(copy_owner->stage->lock==0);
    mutex_lock(&copy_owner->stage->lock);
    pending_check = asr_discard_fixed_locked(copy_owner,&d)==-ESTALE;
    mutex_unlock(&copy_owner->stage->lock);
    if (inject_remove) copy_owner->stage->removed=true;
    if (copy_failure) return n;
    memcpy(dst,src,n); return 0;
}
#include "../../../ps/driver/asr_fixed_submit.c"
#define CHECK(x) do { if (!(x)) { fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#x); exit(1); } } while (0)
static long submit(struct asr_file *f, struct asr_staging_submit *s) { struct asr_staging_submit output; return asr_submit_fixed(f,s,&output); }
int main(void) {
    const struct asr_fixed_projection *p=&asr_fixed_projections[0];
    struct asr_staging stage={0}; struct asr_file file={0}, other={0}; struct asr_buffer b[3]={{0}};
    struct asr_staging_submit s={0}, bad; struct asr_staging_discard d={0};
    size_t i, padded=(p->tx_bytes+4095u)&~(size_t)4095u; u64 baseline=1234;
    CHECK(p->work_count>1 && padded>=p->tx_bytes);
    stage.pool_bytes=UINT64_C(1)<<32; stage.max_buffer_bytes=stage.pool_bytes; stage.used_bytes=baseline;
    file.stage=&stage; other.stage=&stage; copy_owner=&file;
    for (i=0;i<3;++i) { b[i].role=(u32)i+1; file.buffers.slots[i+1]=&b[i]; }
    b[0].logical_bytes=p->tx_bytes; b[0].bytes=padded; b[0].cpu=calloc(1,padded); CHECK(b[0].cpu);
    b[1].logical_bytes=p->rx_bytes; b[2].logical_bytes=p->aggregate_bytes;
    ((u8 *)b[0].cpu)[p->tx_bytes-1]=0xa5;
    memset((u8 *)b[0].cpu+p->tx_bytes,0xcd,padded-p->tx_bytes);
    s.projection_id=p->projection_id; memcpy(s.schedule_sha256,p->sha256,32);
    s.tx.handle=1; s.rx.handle=2; s.aggregate.handle=3; s.tx.generation=s.rx.generation=s.aggregate.generation=1;
    bad=s; bad.schedule_sha256[0]^=1; CHECK(submit(&file,&bad)==-EINVAL);
    bad=s; bad.tx=s.rx; CHECK(submit(&file,&bad)==-EINVAL);
    b[1].logical_bytes++; bad=s; CHECK(submit(&file,&bad)==-EINVAL); b[1].logical_bytes--;
    bad=s; bad.tx.generation++; CHECK(submit(&file,&bad)==-ESTALE);
    b[0].maps=1; bad=s; CHECK(submit(&file,&bad)==-EBUSY); b[0].maps=0;
    stage.pool_bytes=baseline+padded-1; bad=s; CHECK(submit(&file,&bad)==-ENOSPC); stage.pool_bytes=UINT64_C(1)<<32;
    ((u8 *)b[0].cpu)[p->works[0].tx_offset+1]=1; bad=s; CHECK(submit(&file,&bad)==-EINVAL); ((u8 *)b[0].cpu)[p->works[0].tx_offset+1]=0;
    ((u8 *)b[0].cpu)[p->works[1].tx_offset]=1; bad=s; CHECK(submit(&file,&bad)==-EINVAL); ((u8 *)b[0].cpu)[p->works[1].tx_offset]=0;
    CHECK(!stage.job && stage.used_bytes==baseline && !b[0].pins && !b[1].pins && !b[2].pins);
    copy_failure=1; bad=s; CHECK(submit(&file,&bad)==-EFAULT && pending_check); copy_failure=0;
    CHECK(!stage.job && stage.used_bytes==baseline && !b[0].pins && !b[1].pins && !b[2].pins);
    inject_remove=1; bad=s; CHECK(submit(&file,&bad)==-ENODEV && pending_check); inject_remove=0; stage.removed=false;
    CHECK(!stage.job && stage.used_bytes==baseline && !b[0].pins && !b[1].pins && !b[2].pins);
    CHECK(submit(&file,&s)==0 && s.token && pending_check && stage.job && stage.job->published);
    CHECK(stage.used_bytes==baseline+padded && b[0].pins==1 && b[1].pins==1 && b[2].pins==1);
    CHECK(stage.job->snapshot!=b[0].cpu && !memcmp(stage.job->snapshot,b[0].cpu,p->tx_bytes));
    for (i=p->tx_bytes; i<padded; ++i) CHECK(((u8 *)stage.job->snapshot)[i]==0);
    ((u8 *)b[0].cpu)[p->tx_bytes-1]^=1; CHECK(((u8 *)stage.job->snapshot)[p->tx_bytes-1]==0xa5);
    bad=s; bad.token=0; CHECK(submit(&file,&bad)==-EBUSY);
    d.token=s.token; CHECK(asr_discard_fixed_locked(&other,&d)==-ESTALE); d.token++; CHECK(asr_discard_fixed_locked(&file,&d)==-ESTALE); d.token=s.token;
    CHECK(asr_discard_fixed_locked(&file,&d)==0 && asr_discard_fixed_locked(&file,&d)==-ESTALE);
    CHECK(!stage.job && stage.used_bytes==baseline && !b[0].pins && !b[1].pins && !b[2].pins);
    ((u8 *)b[0].cpu)[p->tx_bytes-1]^=1; s.token=0; CHECK(submit(&file,&s)==0); asr_fixed_close_locked(&file);
    CHECK(!stage.job && stage.used_bytes==baseline && !b[0].pins && !b[1].pins && !b[2].pins);
    free(b[0].cpu); puts("PASS host-stub fixed-submit kernel core; no Linux runtime exercised"); return 0;
}
