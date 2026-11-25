/* Independent deterministic P3-004 T-DMA-04/M5.S06 host tests. */
#include "asr_completion.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(c) do { if (!(c)) { fprintf(stderr,"FAIL %s:%d: %s\n", __FILE__,__LINE__,#c); exit(1); } } while (0)
#define RC(expr, want) do { int got_=(expr); if (got_!=(want)) { fprintf(stderr,"FAIL %s:%d: %s returned %d expected %d\n",__FILE__,__LINE__,#expr,got_,(want));exit(1); } } while (0)

static struct asr_completion_cfg cfg(unsigned works)
{
    struct asr_completion_cfg c = {{7, 42}, works, 1000, 100};
    return c;
}
static struct asr_completion_work work(unsigned seq, unsigned tag)
{
    struct asr_completion_work w = {{{7,42},seq,tag}, 21,13,400};
    return w;
}
static struct asr_completion_event event(struct asr_completion_work w,unsigned source)
{
    struct asr_completion_event e;
    memset(&e,0,sizeof(e));
    e.id=w.id; e.source=source; e.outcome=ASR_COMPLETION_EVENT_OK;
    if(source==ASR_COMPLETION_SOURCE_TX) e.cookie=101;
    if(source==ASR_COMPLETION_SOURCE_RX) { e.cookie=202;e.count_valid=2;e.out_bytes=13; }
    if(source==ASR_COMPLETION_SOURCE_PL) { e.count_valid=3;e.in_bytes=21;e.out_bytes=13; }
    return e;
}
static struct asr_completion_view view(struct asr_completion_state *s)
{
    struct asr_completion_view v;
    memset(&v,0,sizeof(v));asr_completion_observe(s,&v);return v;
}
static void start(struct asr_completion_state *s,unsigned works,struct asr_completion_work *w)
{
    struct asr_completion_cfg c=cfg(works);
    *w=work(0,99);memset(s,0,sizeof(*s));
    RC(asr_completion_init(s,&c,100),ASR_COMPLETION_RC_OK);
    RC(asr_completion_begin_work(s,w,110),ASR_COMPLETION_RC_OK);
    RC(asr_completion_bind_cookie(s,&w->id,ASR_COMPLETION_SOURCE_TX,101,111),ASR_COMPLETION_RC_OK);
    RC(asr_completion_bind_cookie(s,&w->id,ASR_COMPLETION_SOURCE_RX,202,112),ASR_COMPLETION_RC_OK);
}
static void three(struct asr_completion_state *s,struct asr_completion_work w,asr_completion_u64 now)
{
    unsigned src;
    for(src=1;src<=3;src++) {struct asr_completion_event e=event(w,src);RC(asr_completion_event(s,&e,now),ASR_COMPLETION_RC_OK);}
}
static void permutations(void)
{
    static const unsigned order[6][3]={{1,2,3},{1,3,2},{2,1,3},{2,3,1},{3,1,2},{3,2,1}};
    unsigned p,i;
    for(p=0;p<6;p++) {
        struct asr_completion_state s;struct asr_completion_work w;struct asr_completion_view v;
        start(&s,1,&w);
        for(i=0;i<3;i++) {
            struct asr_completion_event e=event(w,order[p][i]);
            RC(asr_completion_event(&s,&e,120+i),ASR_COMPLETION_RC_OK);
            v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_PENDING && !v.output_valid && !v.publication_count);
            if(i<2) RC(asr_completion_claim_copy(&s,&w.id,120+i),ASR_COMPLETION_RC_BUSY);
        }
        RC(asr_completion_claim_copy(&s,&w.id,125),ASR_COMPLETION_RC_OK);
        v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_COPYING && v.copy_inflight && !v.output_consumable);
        RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,126),ASR_COMPLETION_RC_OK);
        v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_PENDING && !v.output_consumable && v.publication_count==0);
        RC(asr_completion_retire_work(&s,&w.id,ASR_COMPLETION_PROOF_ALL,127),ASR_COMPLETION_RC_OK);
        RC(asr_completion_publish_success(&s,&w.id.job,128),ASR_COMPLETION_RC_OK);
        v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_SUCCESS && v.output_valid && v.output_consumable && v.publication_count==1);
        RC(asr_completion_publish_success(&s,&w.id.job,129),ASR_COMPLETION_RC_TERMINAL);
    }
    puts("PASS completion permutations");
}
static void identities(void)
{
    struct asr_completion_state s;struct asr_completion_work w;struct asr_completion_view v;
    struct asr_completion_event e,bad;
    unsigned i;
    start(&s,1,&w);e=event(w,1);
    for(i=0;i<5;i++) {
        bad=e;
        if(i==0)bad.id.job.epoch++;
        if(i==1)bad.id.job.job_seq++;
        if(i==2)bad.id.work_seq++;
        if(i==3)bad.id.host_tag++;
        if(i==4)bad.cookie++;
        RC(asr_completion_event(&s,&bad,900),ASR_COMPLETION_RC_STALE);
        v=view(&s);CHECK(v.received_mask==0 && v.result==ASR_COMPLETION_RESULT_PENDING && v.stale_events==i+1);
    }
    /* Stale timestamps must not advance the live clock. */
    RC(asr_completion_event(&s,&e,120),ASR_COMPLETION_RC_OK);
    RC(asr_completion_event(&s,&e,120),ASR_COMPLETION_RC_DUPLICATE);
    v=view(&s);CHECK(v.received_mask==ASR_COMPLETION_MASK_TX && v.duplicate_events==1);
    bad=e;bad.outcome=ASR_COMPLETION_EVENT_ERROR;bad.reason=ASR_COMPLETION_REASON_DMA;bad.raw_status=3;
    RC(asr_completion_event(&s,&bad,121),ASR_COMPLETION_RC_CONFLICT);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && v.conflicting_events==1 && !v.output_consumable);
    puts("PASS completion identities");
}
static void arbitration(void)
{
    struct asr_completion_state s;struct asr_completion_work w;struct asr_completion_event e;struct asr_completion_view v;
    start(&s,1,&w);
    RC(asr_completion_cancel(&s,&w.id.job,120),ASR_COMPLETION_RC_OK);
    e=event(w,2);e.outcome=ASR_COMPLETION_EVENT_ERROR;e.reason=ASR_COMPLETION_REASON_DMA;e.raw_status=77;e.count_valid=0;e.out_bytes=0;
    RC(asr_completion_event(&s,&e,120),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && v.first_error_reason==ASR_COMPLETION_REASON_DMA);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,121),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_ERROR && v.first_error_raw==77 && v.publication_count==1);
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_cancel(&s,&w.id.job,121),ASR_COMPLETION_RC_OK);
    RC(asr_completion_claim_copy(&s,&w.id,121),ASR_COMPLETION_RC_BUSY);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,122),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_CANCELLED && !v.output_consumable);
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,121),ASR_COMPLETION_RC_OK);
    RC(asr_completion_close(&s,&w.id.job,122),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.owner_closed && v.copy_inflight && !v.output_consumable);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_EXECUTOR_QUIET,122),ASR_COMPLETION_RC_INVALID);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_SKIPPED,123),ASR_COMPLETION_RC_OK);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,124),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_CANCELLED && !v.output_consumable);
    /* An unsolicited ABORTED at the work deadline is a protocol fault, not timeout. */
    start(&s,1,&w);e=event(w,3);e.outcome=ASR_COMPLETION_EVENT_ABORTED;e.count_valid=0;e.in_bytes=0;e.out_bytes=0;
    RC(asr_completion_event(&s,&e,510),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && v.first_error_reason==ASR_COMPLETION_REASON_PROTOCOL);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,511),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_ERROR);
    puts("PASS completion arbitration");
}
static void deadlines(void)
{
    struct asr_completion_state s;struct asr_completion_work w;struct asr_completion_view v;
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,510),ASR_COMPLETION_RC_BUSY);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && !v.copy_inflight);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,511),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_TIMEOUT && !v.output_consumable);
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,509),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,510),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && !v.copy_inflight && !v.output_valid);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,511),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_TIMEOUT);
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,121),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,122),ASR_COMPLETION_RC_OK);
    RC(asr_completion_retire_work(&s,&w.id,ASR_COMPLETION_PROOF_ALL,1100),ASR_COMPLETION_RC_BUSY);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && v.result==ASR_COMPLETION_RESULT_PENDING);
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,121),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,122),ASR_COMPLETION_RC_OK);
    RC(asr_completion_retire_work(&s,&w.id,ASR_COMPLETION_PROOF_ALL,123),ASR_COMPLETION_RC_OK);
    RC(asr_completion_publish_success(&s,&w.id.job,1100),ASR_COMPLETION_RC_BUSY);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && !v.output_valid);
    /* A last successful event at the exact work deadline cannot win over timeout. */
    start(&s,1,&w);
    {struct asr_completion_event a=event(w,1),b=event(w,2),c=event(w,3);
     RC(asr_completion_event(&s,&a,509),ASR_COMPLETION_RC_OK);
     RC(asr_completion_event(&s,&b,509),ASR_COMPLETION_RC_OK);
     RC(asr_completion_event(&s,&c,510),ASR_COMPLETION_RC_OK);}
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && !v.output_consumable);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,511),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_TIMEOUT);
    puts("PASS completion deadlines");
}
static void recovery(void)
{
    struct asr_completion_state s;struct asr_completion_work w;struct asr_completion_view v;
    start(&s,1,&w);
    RC(asr_completion_tick(&s,510),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && v.recovery_deadline_ns==610);
    RC(asr_completion_stop_proof(&s,&w.id.job,0,511),ASR_COMPLETION_RC_OK);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_TX_QUIET,511),ASR_COMPLETION_RC_OK);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_TX_QUIET,511),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_PENDING && !v.buffers_reusable && !v.release_allowed);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,610),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_OFFLINE && v.device_offline && !v.buffers_reusable && v.release_allowed && v.publication_count==1);
    RC(asr_completion_tick(&s,611),ASR_COMPLETION_RC_TERMINAL);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_OFFLINE && v.publication_count==1);
    start(&s,1,&w);RC(asr_completion_tick(&s,510),ASR_COMPLETION_RC_OK);
    RC(asr_completion_tick(&s,610),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_OFFLINE && !v.release_allowed);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,611),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_OFFLINE && v.release_allowed && !v.buffers_reusable && v.publication_count==1);
    /* A copy claim can outlive the supervisor; its late return only enables cleanup. */
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,121),ASR_COMPLETION_RC_OK);
    RC(asr_completion_cancel(&s,&w.id.job,122),ASR_COMPLETION_RC_OK);
    RC(asr_completion_tick(&s,222),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_OFFLINE && v.copy_inflight && !v.release_allowed);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_SKIPPED,223),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_OFFLINE && !v.copy_inflight && !v.buffers_reusable);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,224),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_OFFLINE && v.release_allowed && !v.buffers_reusable && v.publication_count==1);
    puts("PASS completion recovery");
}
static void multiwork(void)
{
    struct asr_completion_state s;struct asr_completion_work w,w2;struct asr_completion_view v;
    struct asr_completion_event stale,e;unsigned src;
    start(&s,2,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,121),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,122),ASR_COMPLETION_RC_OK);
    RC(asr_completion_retire_work(&s,&w.id,ASR_COMPLETION_PROOF_ALL,123),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.completed_works==1 && v.result==ASR_COMPLETION_RESULT_PENDING && !v.output_consumable);
    w2=work(1,100);RC(asr_completion_begin_work(&s,&w2,124),ASR_COMPLETION_RC_OK);
    RC(asr_completion_bind_cookie(&s,&w2.id,ASR_COMPLETION_SOURCE_TX,103,125),ASR_COMPLETION_RC_OK);
    RC(asr_completion_bind_cookie(&s,&w2.id,ASR_COMPLETION_SOURCE_RX,204,125),ASR_COMPLETION_RC_OK);
    RC(asr_completion_retire_work(&s,&w.id,ASR_COMPLETION_PROOF_ALL,126),ASR_COMPLETION_RC_STALE);
    stale=event(w,1);RC(asr_completion_event(&s,&stale,126),ASR_COMPLETION_RC_STALE);
    v=view(&s);CHECK(v.received_mask==0 && v.completed_works==1);
    for(src=1;src<=3;src++) {e=event(w2,src);if(src==1)e.cookie=103;if(src==2)e.cookie=204;RC(asr_completion_event(&s,&e,127),ASR_COMPLETION_RC_OK);}
    RC(asr_completion_claim_copy(&s,&w2.id,128),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w2.id,ASR_COMPLETION_COPY_OK,129),ASR_COMPLETION_RC_OK);
    RC(asr_completion_retire_work(&s,&w2.id,ASR_COMPLETION_PROOF_ALL,130),ASR_COMPLETION_RC_OK);
    RC(asr_completion_publish_success(&s,&w2.id.job,131),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_SUCCESS && v.completed_works==2 && v.publication_count==1);
    puts("PASS completion multiwork");
}
static void early_and_publication_races(void)
{
    struct asr_completion_state s;struct asr_completion_work w;struct asr_completion_cfg c=cfg(1);struct asr_completion_event e;struct asr_completion_view v;
    memset(&s,0,sizeof(s));w=work(0,99);
    RC(asr_completion_init(&s,&c,100),ASR_COMPLETION_RC_OK);
    RC(asr_completion_begin_work(&s,&w,110),ASR_COMPLETION_RC_OK);
    e=event(w,2);RC(asr_completion_event(&s,&e,111),ASR_COMPLETION_RC_STALE);
    RC(asr_completion_bind_cookie(&s,&w.id,ASR_COMPLETION_SOURCE_RX,202,112),ASR_COMPLETION_RC_OK);
    RC(asr_completion_event(&s,&e,113),ASR_COMPLETION_RC_OK);
    RC(asr_completion_bind_cookie(&s,&w.id,ASR_COMPLETION_SOURCE_TX,101,114),ASR_COMPLETION_RC_OK);
    e=event(w,1);RC(asr_completion_event(&s,&e,115),ASR_COMPLETION_RC_OK);
    e=event(w,3);RC(asr_completion_event(&s,&e,116),ASR_COMPLETION_RC_OK);
    RC(asr_completion_claim_copy(&s,&w.id,117),ASR_COMPLETION_RC_OK);
    RC(asr_completion_claim_copy(&s,&w.id,117),ASR_COMPLETION_RC_BUSY);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,118),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,118),ASR_COMPLETION_RC_DUPLICATE);
    RC(asr_completion_retire_work(&s,&w.id,ASR_COMPLETION_PROOF_ALL,119),ASR_COMPLETION_RC_OK);
    RC(asr_completion_retire_work(&s,&w.id,ASR_COMPLETION_PROOF_ALL,119),ASR_COMPLETION_RC_DUPLICATE);
    e=event(w,1);RC(asr_completion_event(&s,&e,119),ASR_COMPLETION_RC_STALE);
    RC(asr_completion_close(&s,&w.id.job,120),ASR_COMPLETION_RC_OK);
    RC(asr_completion_publish_success(&s,&w.id.job,120),ASR_COMPLETION_RC_BUSY);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,121),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_CANCELLED && !v.output_consumable);
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,121),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,122),ASR_COMPLETION_RC_OK);
    /* Completed copy is no longer constrained by the old work deadline. */
    RC(asr_completion_retire_work(&s,&w.id,ASR_COMPLETION_PROOF_ALL,600),ASR_COMPLETION_RC_OK);
    RC(asr_completion_publish_success(&s,&w.id.job,601),ASR_COMPLETION_RC_OK);
    RC(asr_completion_close(&s,&w.id.job,602),ASR_COMPLETION_RC_TERMINAL);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_SUCCESS && v.output_valid && !v.output_consumable && v.publication_count==1);
    start(&s,1,&w);RC(asr_completion_tick(&s,509),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_ACTIVE);
    RC(asr_completion_tick(&s,510),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING);
    RC(asr_completion_tick(&s,511),ASR_COMPLETION_RC_OK);
    v=view(&s);CHECK(v.result==ASR_COMPLETION_RESULT_PENDING);
    start(&s,1,&w);three(&s,w,120);
    RC(asr_completion_claim_copy(&s,&w.id,121),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_OK,122),ASR_COMPLETION_RC_OK);
    RC(asr_completion_copy_done(&s,&w.id,ASR_COMPLETION_COPY_FAILED,122),ASR_COMPLETION_RC_CONFLICT);
    v=view(&s);CHECK(v.phase==ASR_COMPLETION_PHASE_RECOVERING && !v.output_consumable);
    puts("PASS completion early and publication races");
}
static void invalid_inputs(void)
{
    struct asr_completion_state s;struct asr_completion_cfg c;struct asr_completion_work w;struct asr_completion_view a,b;
    memset(&s,0,sizeof(s));c=cfg(1);c.id.epoch=0;RC(asr_completion_init(&s,&c,100),ASR_COMPLETION_RC_INVALID);
    c=cfg(1);c.work_count=0;RC(asr_completion_init(&s,&c,100),ASR_COMPLETION_RC_INVALID);
    c=cfg(1);c.job_budget_ns=0;RC(asr_completion_init(&s,&c,100),ASR_COMPLETION_RC_INVALID);
    c=cfg(1);c.job_budget_ns=UINT64_MAX;RC(asr_completion_init(&s,&c,100),ASR_COMPLETION_RC_INVALID);
    c=cfg(1);RC(asr_completion_init(&s,&c,100),ASR_COMPLETION_RC_OK);
    a=view(&s);RC(asr_completion_init(&s,&c,101),ASR_COMPLETION_RC_BUSY);b=view(&s);CHECK(memcmp(&a,&b,sizeof(a))==0);
    w=work(0,0);a=view(&s);RC(asr_completion_begin_work(&s,&w,110),ASR_COMPLETION_RC_INVALID);
    b=view(&s);CHECK(memcmp(&a,&b,sizeof(a))==0);
    w=work(0,99);w.expect_in_bytes=0;RC(asr_completion_begin_work(&s,&w,110),ASR_COMPLETION_RC_INVALID);
    w=work(0,99);w.expect_out_bytes=(asr_completion_u64)UINT32_MAX+1;RC(asr_completion_begin_work(&s,&w,110),ASR_COMPLETION_RC_INVALID);
    start(&s,1,&w);a=view(&s);
    {struct asr_completion_event e=event(w,1);e.count_valid=ASR_COMPLETION_COUNT_OUT;e.out_bytes=13;
     RC(asr_completion_event(&s,&e,120),ASR_COMPLETION_RC_INVALID);}
    b=view(&s);CHECK(memcmp(&a,&b,sizeof(a))==0);
    {struct asr_completion_event e=event(w,3);e.cookie=101;
     RC(asr_completion_event(&s,&e,120),ASR_COMPLETION_RC_INVALID);}
    b=view(&s);CHECK(memcmp(&a,&b,sizeof(a))==0);
    start(&s,1,&w);
    {struct asr_completion_event e=event(w,2);e.out_bytes=12;
     RC(asr_completion_event(&s,&e,120),ASR_COMPLETION_RC_OK);}
    a=view(&s);CHECK(a.phase==ASR_COMPLETION_PHASE_RECOVERING && a.first_error_reason==ASR_COMPLETION_REASON_LENGTH);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,121),ASR_COMPLETION_RC_OK);
    b=view(&s);CHECK(b.result==ASR_COMPLETION_RESULT_ERROR && !b.output_consumable);
    start(&s,1,&w);
    {struct asr_completion_event e=event(w,1);e.outcome=ASR_COMPLETION_EVENT_ERROR;e.reason=ASR_COMPLETION_REASON_DMA;e.raw_status=5;
     RC(asr_completion_event(&s,&e,120),ASR_COMPLETION_RC_OK);
     e.raw_status=7;RC(asr_completion_event(&s,&e,120),ASR_COMPLETION_RC_DUPLICATE);}
    a=view(&s);CHECK(a.first_error_raw==5 && a.duplicate_events==1);
    puts("PASS completion input validation");
}
static void observation(void)
{
    struct asr_completion_state s;struct asr_completion_work w;struct asr_completion_view a,b;
    start(&s,1,&w);a=view(&s);
    RC(asr_completion_wait(&s,&w.id.job,130,150,&b),ASR_COMPLETION_RC_OK);
    CHECK(b.result==ASR_COMPLETION_RESULT_PENDING);
    RC(asr_completion_wait(&s,&w.id.job,150,150,&b),ASR_COMPLETION_RC_WAIT_EXPIRED);
    CHECK(b.result==ASR_COMPLETION_RESULT_PENDING && !b.buffers_reusable && !b.output_consumable);
    b=view(&s);CHECK(b.phase==a.phase && b.received_mask==a.received_mask && b.publication_count==a.publication_count);
    RC(asr_completion_tick(&s,149),ASR_COMPLETION_RC_OK);
    a=view(&s);RC(asr_completion_tick(&s,148),ASR_COMPLETION_RC_INVALID);b=view(&s);
    CHECK(memcmp(&a,&b,sizeof(a))==0);
    /* Waiting is observational even after execution deadlines, until independent timer ticks. */
    start(&s,1,&w);a=view(&s);
    RC(asr_completion_wait(&s,&w.id.job,1200,1150,&b),ASR_COMPLETION_RC_WAIT_EXPIRED);
    CHECK(b.result==ASR_COMPLETION_RESULT_PENDING && !b.buffers_reusable);
    RC(asr_completion_wait(&s,&w.id.job,1300,1250,&b),ASR_COMPLETION_RC_WAIT_EXPIRED);
    b=view(&s);CHECK(memcmp(&a,&b,sizeof(a))==0);
    RC(asr_completion_tick(&s,510),ASR_COMPLETION_RC_OK);
    b=view(&s);CHECK(b.phase==ASR_COMPLETION_PHASE_RECOVERING && b.result==ASR_COMPLETION_RESULT_PENDING);
    RC(asr_completion_stop_proof(&s,&w.id.job,ASR_COMPLETION_PROOF_ALL,511),ASR_COMPLETION_RC_OK);
    a=view(&s);RC(asr_completion_wait(&s,&w.id.job,512,600,&b),ASR_COMPLETION_RC_TERMINAL);
    CHECK(b.result==ASR_COMPLETION_RESULT_TIMEOUT);b=view(&s);CHECK(memcmp(&a,&b,sizeof(a))==0);
    puts("PASS completion observation");
}
int main(void)
{
    permutations();identities();arbitration();deadlines();recovery();multiwork();early_and_publication_races();invalid_inputs();observation();
    puts("PASS completion ALL");return 0;
}
