/* Independent P2-004 finite session oracle. Synthetic host data only. */
#include "asr_mic_finite_session.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MUST(expr,want) do { int got_=(int)(expr); if(got_!=(int)(want)) { \
  fprintf(stderr,"FAIL %s:%d: %s got=%d expected=%d\n",__FILE__,__LINE__,#expr,got_,(int)(want));exit(1); } } while(0)
#define CHECK(cond) do { if(!(cond)) {fprintf(stderr,"FAIL %s:%d: %s\n",__FILE__,__LINE__,#cond);exit(1);} } while(0)
#define A(x) ASR_MIC_FINITE_ACTION_##x
#define RC(x) ASR_MIC_FINITE_RC_##x
#define F(x) ASR_MIC_FINITE_F_##x
#define R(x) ASR_MIC_FINITE_REASON_##x
#define O(x) ASR_MIC_FINITE_OUTCOME_##x
#define RES(x) ASR_MIC_FINITE_RESULT_##x
#define PH(x) ASR_MIC_FINITE_PHASE_##x
#define PR(x) ASR_AUDIO_PERIOD_RC_##x
#define PP(x) ASR_AUDIO_PERIOD_PROOF_##x
#define MAXS 64
#define P 4
#define EPOCH 9
struct fixture {
 struct asr_audio_period_state period;
 struct asr_audio_period_slot slots[MAXS];
 struct asr_audio_period_slot_config slot_cfg[MAXS];
 struct asr_audio_period_id pid[MAXS];
 struct asr_mic_finite_session session;
 struct asr_mic_finite_id id;
 struct asr_mic_finite_cfg cfg;
 struct asr_mic_finite_facts facts;
 unsigned n;
 uint64_t now;
 unsigned char dma[MAXS][4*P], guards[MAXS][2], archive[MAXS*4*P];
};
static uint32_t crc32_data(const unsigned char *p,size_t n) {
 uint32_t c=UINT32_C(0xffffffff); size_t i; unsigned k;
 for(i=0;i<n;i++) {c^=p[i];for(k=0;k<8;k++)c=(c>>1)^((c&1u)?UINT32_C(0xedb88320):0u);}
 return c^UINT32_C(0xffffffff);
}
static void snapshot(struct fixture *f) {asr_audio_period_observe(&f->period,&f->facts.period);}
static struct asr_mic_finite_view view(struct fixture *f) {struct asr_mic_finite_view v;asr_mic_finite_session_observe(&f->session,&v);return v;}
static void init_ex(struct fixture *f,unsigned n,uint64_t budget,int baseline) {
 struct asr_audio_period_cfg p={0}; struct asr_audio_period_view pv; unsigned i;
 memset(f,0,sizeof(*f));f->n=n; f->now=10;f->id.session_id=33;f->id.capture_epoch=EPOCH;
 p.slot_count=n;p.period_samples=P;p.sample_rate_hz=48000;p.valid_bits=24;p.min_ready=n;p.recovery_budget_ns=10000;
 for(i=0;i<n;i++){f->slot_cfg[i].buffer_handle=i+1;f->slot_cfg[i].allocation_generation=1;f->slot_cfg[i].capacity_bytes=4*P;}
 MUST(asr_audio_period_init(&f->period,&p,f->slots,f->slot_cfg,f->now),PR(OK));
 if(baseline) {
  struct asr_audio_period_event e;struct asr_audio_period_lease lease;
  MUST(asr_audio_period_begin_epoch(&f->period,EPOCH-1,f->now),PR(OK));
  for(i=0;i<n;i++) {MUST(asr_audio_period_queue(&f->period,i,f->now,&f->pid[i]),PR(OK));
   MUST(asr_audio_period_bind_cookie(&f->period,&f->pid[i],10+i,f->now),PR(OK));
   MUST(asr_audio_period_device(&f->period,&f->pid[i],f->now),PR(OK));}
  MUST(asr_audio_period_run(&f->period,EPOCH-1,ASR_AUDIO_PERIOD_READY_ALL,f->now),PR(OK));
  for(i=0;i<n;i++) {memset(&e,0,sizeof(e));e.id=f->pid[i];e.cookie=10+i;e.actual_bytes=4*P;
   MUST(asr_audio_period_complete(&f->period,&e,f->now),PR(OK));}
  for(i=0;i<n;i++) {MUST(asr_audio_period_acquire(&f->period,f->now,&lease),PR(OK));
   MUST(asr_audio_period_release(&f->period,&lease.key,f->now),PR(OK));
   MUST(asr_audio_period_retire_descriptor(&f->period,&f->pid[i],f->now),PR(OK));}
  MUST(asr_audio_period_invalidate(&f->period,EPOCH-1,ASR_AUDIO_PERIOD_REASON_STOP,0,f->now),PR(OK));
  MUST(asr_audio_period_stop_proof(&f->period,EPOCH-1,PP(ALL),f->now),PR(OK));
 }
 MUST(asr_audio_period_begin_epoch(&f->period,EPOCH,f->now),PR(OK));asr_audio_period_observe(&f->period,&pv);
 if(baseline)CHECK(pv.published_periods==n && pv.released_leases==n);
 f->cfg.id=f->id;f->cfg.period_samples=P;f->cfg.period_count=n;f->cfg.config_budget_ns=budget;
 f->cfg.arm_budget_ns=budget;f->cfg.capture_budget_ns=budget;f->cfg.cleanup_budget_ns=budget;
 MUST(asr_mic_finite_session_init(&f->session,&f->cfg,&pv,f->now),RC(OK));snapshot(f);
}
static void init(struct fixture *f,unsigned n,uint64_t budget) {init_ex(f,n,budget,0);}
static struct asr_mic_finite_ticket claim(struct fixture *f,unsigned action) {
 struct asr_mic_finite_ticket t; memset(&t,0,sizeof(t));
 MUST(asr_mic_finite_session_claim(&f->session,&f->id,action,++f->now,&t),RC(OK));CHECK(t.id.session_id==f->id.session_id&&t.id.capture_epoch==EPOCH&&t.action==action&&t.serial!=0);return t;
}
static void done(struct fixture *f,struct asr_mic_finite_ticket *t) {
 MUST(asr_mic_finite_session_complete(&f->session,t,O(OK),R(NONE),0,&f->facts,++f->now),RC(OK));
}
static void configure(struct fixture *f) {
 struct asr_mic_finite_ticket t=claim(f,A(CONFIG)); f->facts.flags=F(CODEC_READY)|F(RESET_READY)|F(WINDOW_VALID);snapshot(f);done(f,&t);
}
static void prepare(struct fixture *f) {
 unsigned i;struct asr_mic_finite_ticket t=claim(f,A(PREPARE));
 for(i=0;i<f->n;i++){
  MUST(asr_audio_period_queue(&f->period,i,f->now,&f->pid[i]),PR(OK));
  MUST(asr_audio_period_bind_cookie(&f->period,&f->pid[i],100+i,f->now),PR(OK));
  MUST(asr_audio_period_device(&f->period,&f->pid[i],f->now),PR(OK));
 }
 snapshot(f);done(f,&t);
}
static void issue_and_start(struct fixture *f) {
 struct asr_mic_finite_ticket t=claim(f,A(ISSUE));
 MUST(asr_audio_period_run(&f->period,EPOCH,ASR_AUDIO_PERIOD_READY_ALL,f->now),PR(OK));
 f->facts.flags=F(DMA_ARMED);snapshot(f);done(f,&t);
 t=claim(f,A(START));f->facts.flags=F(START_ACCEPTED);snapshot(f);done(f,&t);
}
static void capture_prepare(struct fixture *f) {
 struct asr_audio_period_event e; unsigned i,j; uint32_t crc;
 for(i=0;i<f->n;i++) { f->guards[i][0]=0xa5; f->guards[i][1]=0x5a; }
 for(i=0;i<f->n;i++) for(j=0;j<P;j++) {
  uint32_t word=(i*P+j)*4099u; if((i+j)&1u) word|=UINT32_C(0xff800000);
  f->dma[i][4*j]=(unsigned char)word; f->dma[i][4*j+1]=(unsigned char)(word>>8);
  f->dma[i][4*j+2]=(unsigned char)(word>>16); f->dma[i][4*j+3]=(unsigned char)(word>>24);
 }
 for(i=f->n;i>0;i--){unsigned k=i-1;memset(&e,0,sizeof(e));e.id=f->pid[k];e.cookie=100+k;e.actual_bytes=4*P;e.outcome=ASR_AUDIO_PERIOD_EVENT_OK;MUST(asr_audio_period_complete(&f->period,&e,f->now),PR(OK));}
 for(i=0;i<f->n;i++)memcpy(f->archive+i*4*P,f->dma[i],4*P);
 crc=crc32_data(f->archive,f->n*4*P);memset(f->archive,0,sizeof(f->archive));
 f->facts.flags=F(SOURCE_CLOSED)|F(DRAINED)|F(SOURCE_VALID)|F(CLOCK_VALID)|F(CALLBACKS_DRAINED);
 f->facts.source_count=f->facts.push_count=f->facts.axis_count=f->facts.ref_sample_count=f->n*P;
 f->facts.axis_packets=f->n;f->facts.source_crc32=f->facts.axis_crc32=crc;snapshot(f);
}
static void capture(struct fixture *f) {
 capture_prepare(f);
 {struct asr_mic_finite_facts incomplete=f->facts;incomplete.flags &= ~F(CLOCK_VALID);
  MUST(asr_mic_finite_session_capture(&f->session,&f->id,&incomplete,++f->now),RC(BUSY));
  CHECK(!view(f).capture_ready);}
 MUST(asr_mic_finite_session_capture(&f->session,&f->id,&f->facts,++f->now),RC(OK));
}
static struct asr_mic_finite_ticket copy_prepared(struct fixture *f) {
 struct asr_audio_period_lease lease;struct asr_mic_finite_ticket t=claim(f,A(COPY));unsigned i;
 for(i=0;i<f->n;i++){
  MUST(asr_audio_period_acquire(&f->period,f->now,&lease),PR(OK));CHECK(lease.key.period.sequence==i && lease.buffer_handle==i+1 && lease.length_bytes==4*P);
  CHECK(f->guards[i][0]==0xa5 && f->guards[i][1]==0x5a);
  for(unsigned j=0;j<P;j++) CHECK(f->dma[i][4*j+3]==((f->dma[i][4*j+2]&128u)?255u:0u));
  memcpy(f->archive+i*4*P,f->dma[i],4*P);
  MUST(asr_audio_period_release(&f->period,&lease.key,f->now),PR(OK));
  MUST(asr_audio_period_retire_descriptor(&f->period,&f->pid[i],f->now),PR(OK));
 }
 f->facts.flags=F(GUARDS_OK)|F(PCM_OK)|F(ARCHIVE_SEALED);f->facts.cpu_crc32=crc32_data(f->archive,f->n*4*P);
 f->facts.archive_bytes=f->n*4*P;f->facts.copied_periods=f->facts.released_periods=f->n;snapshot(f);return t;
}
static void copy_and_seal(struct fixture *f) {struct asr_mic_finite_ticket t=copy_prepared(f);done(f,&t);}
static void cleanup(struct fixture *f) {
 struct asr_mic_finite_ticket t;
 MUST(asr_audio_period_close(&f->period,f->now),PR(OK));
 t=claim(f,A(STOP));MUST(asr_audio_period_stop_proof(&f->period,EPOCH,PP(DMA_QUIET)|PP(CALLBACKS_DRAINED),f->now),PR(OK));
 f->facts.flags=F(DMA_QUIET)|F(CALLBACKS_DRAINED);snapshot(f);done(f,&t);
 t=claim(f,A(RESET));MUST(asr_audio_period_stop_proof(&f->period,EPOCH,PP(ALL),f->now),PR(OK));
 f->facts.flags=F(SOURCE_QUIET)|F(STREAM_CLEAR)|F(RESET_READY);snapshot(f);done(f,&t);
 t=claim(f,A(RELEASE));f->facts.flags=F(RESOURCES_RELEASED);snapshot(f);done(f,&t);
}
static void healthy(unsigned n) {
 struct fixture f;struct asr_mic_finite_view v;init(&f,n,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);copy_and_seal(&f);cleanup(&f);
 CHECK(!memcmp(f.archive,f.dma,n*4*P));MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);
 CHECK(v.result==RES(SUCCESS)&&v.publication_count==1&&v.record_published==1&&v.resources_released==1);
 MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(TERMINAL));
 printf("PASS session %s\n",n==2?"short":"long");
}
static void identities(void) {
 struct fixture f;struct asr_mic_finite_ticket t,bad,out;struct asr_mic_finite_view v;struct asr_mic_finite_id old;
 init(&f,2,1000);snapshot(&f);
 MUST(asr_mic_finite_session_init(&f.session,&f.cfg,&f.facts.period,f.now),RC(BUSY));
 memset(&out,0xa5,sizeof(out));
 MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(CONFIG),f.now-1,&out),RC(INVALID));
 CHECK(out.serial==UINT64_C(0xa5a5a5a5a5a5a5a5));v=view(&f);CHECK(v.phase==PH(CONFIG)&&!v.inflight_serial);
 MUST(asr_mic_finite_session_publish(&f.session,&f.id,f.now),RC(BUSY));
 t=claim(&f,A(CONFIG));memset(&out,0xa5,sizeof(out));
 MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(CONFIG),f.now,&out),RC(BUSY));
 CHECK(out.serial==UINT64_C(0xa5a5a5a5a5a5a5a5));
 old=f.id;old.capture_epoch++;
 MUST(asr_mic_finite_session_claim(&f.session,&old,A(CONFIG),f.now+1000,&out),RC(STALE));
 bad=t;bad.serial++;MUST(asr_mic_finite_session_complete(&f.session,&bad,O(SKIPPED),R(NONE),0,NULL,f.now+1000),RC(STALE));
 bad=t;bad.action=A(ISSUE);MUST(asr_mic_finite_session_complete(&f.session,&bad,O(OK),R(NONE),0,&f.facts,f.now),RC(CONFLICT));
 v=view(&f);CHECK(v.inflight_serial==t.serial&&v.inflight_action==A(CONFIG)&&v.phase==PH(CLEANUP)&&v.first_error_reason==R(PROTOCOL));
 MUST(asr_mic_finite_session_complete(&f.session,&t,O(SKIPPED),R(NONE),0,NULL,++f.now),RC(OK));
 MUST(asr_mic_finite_session_complete(&f.session,&t,O(SKIPPED),R(NONE),0,NULL,f.now),RC(STALE));
 cleanup(&f);MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);CHECK(v.result==RES(ERROR)&&!v.record_published);
 printf("PASS session identity\n");
}
static void deadline(void) {
 struct fixture f;struct asr_mic_finite_ticket t;struct asr_mic_finite_view v;struct asr_audio_period_view p;
 init(&f,2,100);v=view(&f);CHECK(v.config_deadline_ns==110);
 MUST(asr_mic_finite_session_tick(&f.session,109),RC(OK));v=view(&f);CHECK(v.phase==PH(CONFIG)&&!v.execution_expired);
 MUST(asr_mic_finite_session_tick(&f.session,110),RC(OK));v=view(&f);CHECK(v.phase==PH(CLEANUP)&&v.execution_expired&&!v.record_published);
 init(&f,2,100);configure(&f);v=view(&f);f.now=v.arm_deadline_ns;
 MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(PREPARE),f.now,&t),RC(BUSY));v=view(&f);CHECK(v.phase==PH(CLEANUP)&&v.execution_expired);
 init(&f,2,100);configure(&f);prepare(&f);issue_and_start(&f);v=view(&f);f.now=v.capture_deadline_ns;
 MUST(asr_mic_finite_session_tick(&f.session,f.now),RC(OK));v=view(&f);CHECK(v.phase==PH(CLEANUP)&&v.execution_expired&&!v.record_sealed);
 init(&f,2,100);snapshot(&f);p=f.facts.period;
 {struct asr_mic_finite_session fresh;struct asr_mic_finite_cfg cfg=f.cfg;memset(&fresh,0,sizeof(fresh));
  MUST(asr_mic_finite_session_init(&fresh,&cfg,&p,UINT64_MAX-5),RC(INVALID));}
 init(&f,2,1000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);t=copy_prepared(&f);
 v=view(&f);f.now=v.capture_deadline_ns;f.facts.cpu_crc32^=1;
 MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&f.facts,f.now),RC(CONFLICT));v=view(&f);
 CHECK(v.first_error_reason==R(CRC)&&!v.record_sealed&&v.phase==PH(CLEANUP));
 init(&f,2,1000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);t=copy_prepared(&f);
 v=view(&f);f.now=v.capture_deadline_ns;
 MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&f.facts,f.now),RC(OK));v=view(&f);
 CHECK(v.execution_expired&&!v.record_sealed&&v.phase==PH(CLEANUP));
 {unsigned stage;int delta;
  for(stage=0;stage<4;stage++) for(delta=-1;delta<=1;delta++) {
   uint64_t target;init(&f,2,1000);
   if(stage>=1)configure(&f);
   if(stage>=2){prepare(&f);issue_and_start(&f);}
   if(stage>=3){capture(&f);t=copy_prepared(&f);(void)t;}
   v=view(&f);target=(stage==0?v.config_deadline_ns:stage==1?v.arm_deadline_ns:v.capture_deadline_ns);
   f.now=(uint64_t)((int64_t)target+delta);
   MUST(asr_mic_finite_session_tick(&f.session,f.now),RC(OK));v=view(&f);
   if(delta<0) CHECK(!v.execution_expired && v.phase==(stage==0?PH(CONFIG):stage==1?PH(ARM):stage==2?PH(CAPTURE):PH(COPY)));
   else CHECK(v.execution_expired && v.phase==PH(CLEANUP) && !v.record_sealed);
  }
 }
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);copy_and_seal(&f);
 MUST(asr_audio_period_close(&f.period,f.now),PR(OK));t=claim(&f,A(STOP));
 MUST(asr_audio_period_stop_proof(&f.period,EPOCH,PP(DMA_QUIET)|PP(CALLBACKS_DRAINED),f.now),PR(OK));
 f.facts.flags=F(DMA_QUIET)|F(CALLBACKS_DRAINED);snapshot(&f);done(&f,&t);
 t=claim(&f,A(RESET));MUST(asr_audio_period_stop_proof(&f.period,EPOCH,PP(ALL),f.now),PR(OK));
 f.facts.flags=F(SOURCE_QUIET)|F(STREAM_CLEAR)|F(RESET_READY);snapshot(&f);v=view(&f);f.now=v.cleanup_deadline_ns;
 MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&f.facts,f.now),RC(OK));v=view(&f);
 CHECK(v.result==RES(OFFLINE)&&v.release_allowed&&!v.record_published);
 init(&f,2,100);v=view(&f);f.now=v.config_deadline_ns;
 MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(STOP),f.now,&t),RC(OK));
 MUST(asr_audio_period_close(&f.period,f.now),PR(OK));
 MUST(asr_audio_period_stop_proof(&f.period,EPOCH,PP(DMA_QUIET)|PP(CALLBACKS_DRAINED),f.now),PR(OK));
 f.facts.flags=F(DMA_QUIET)|F(CALLBACKS_DRAINED);snapshot(&f);
 MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&f.facts,f.now),RC(OK));
 v=view(&f);CHECK(v.execution_expired&&v.phase==PH(CLEANUP)&&v.cleanup_step==ASR_MIC_FINITE_CLEANUP_NEED_RESET);
 init(&f,2,1000);MUST(asr_mic_finite_session_cancel(&f.session,&f.id,++f.now),RC(OK));
 MUST(asr_audio_period_close(&f.period,f.now),PR(OK));v=view(&f);f.now=v.cleanup_deadline_ns;
 memset(&t,0xa5,sizeof(t));
 MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(STOP),f.now,&t),RC(OFFLINE));
 CHECK(t.serial==UINT64_C(0xa5a5a5a5a5a5a5a5));v=view(&f);CHECK(v.device_offline&&!v.inflight_serial);
 MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(STOP),f.now,&t),RC(OK));
 CHECK(t.action==A(STOP)&&t.serial!=0);
 printf("PASS session deadlines\n");
}
static void evidence(void) {
 struct fixture f;struct asr_mic_finite_view v;struct asr_mic_finite_facts bad;
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);
 MUST(asr_mic_finite_session_capture(&f.session,&f.id,&f.facts,++f.now),RC(DUPLICATE));
 bad=f.facts;bad.period.stale_events++;
 MUST(asr_mic_finite_session_capture(&f.session,&f.id,&bad,++f.now),RC(DUPLICATE));
 bad=f.facts;bad.source_crc32^=1;
 MUST(asr_mic_finite_session_capture(&f.session,&f.id,&bad,++f.now),RC(CONFLICT));
 v=view(&f);CHECK(v.phase==PH(CLEANUP)&&v.first_error_reason==R(PROTOCOL)&&!v.record_sealed);
 cleanup(&f);MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);CHECK(v.result==RES(ERROR)&&!v.record_published);
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);
 bad=f.facts;bad.period.capture_epoch++;
 MUST(asr_mic_finite_session_capture(&f.session,&f.id,&bad,++f.now),RC(CONFLICT));v=view(&f);
 CHECK(v.first_error_reason==R(PROTOCOL));
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);
 bad=f.facts;bad.period.slot_count++;
 MUST(asr_mic_finite_session_capture(&f.session,&f.id,&bad,++f.now),RC(CONFLICT));v=view(&f);
 CHECK(v.first_error_reason==R(PROTOCOL));
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);
 {struct asr_mic_finite_ticket t=claim(&f,A(COPY));bad=f.facts;bad.flags=F(GUARDS_OK)|F(PCM_OK)|F(ARCHIVE_SEALED);bad.period.capture_epoch++;
  MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&bad,++f.now),RC(CONFLICT));
  v=view(&f);CHECK(v.first_error_reason==R(PROTOCOL)&&v.inflight_action==A(NONE));}
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);
 bad=f.facts;bad.error_mask=4;bad.source_crc32^=1;
 MUST(asr_mic_finite_session_capture(&f.session,&f.id,&bad,++f.now),RC(CONFLICT));v=view(&f);
 CHECK(v.first_error_reason==R(SOURCE)&&v.phase==PH(CLEANUP));
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);
 MUST(asr_mic_finite_session_fail(&f.session,&f.id,R(SOURCE),77,++f.now),RC(OK));
 f.facts.error_mask=0;cleanup(&f);MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);
 CHECK(v.result==RES(ERROR)&&v.first_error_reason==R(SOURCE)&&v.first_error_raw==77&&v.resources_released);
 init_ex(&f,2,10000,1);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);copy_and_seal(&f);cleanup(&f);
 MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);CHECK(v.result==RES(SUCCESS));
 init(&f,2,10000);MUST(asr_mic_finite_session_cancel(&f.session,&f.id,++f.now),RC(OK));
 MUST(asr_audio_period_close(&f.period,f.now),PR(OK));
 {struct asr_mic_finite_ticket t=claim(&f,A(STOP)),noticket;
  f.facts.flags=F(DMA_QUIET)|F(CALLBACKS_DRAINED);snapshot(&f);
  MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&f.facts,++f.now),RC(CONFLICT));
  v=view(&f);CHECK(v.cleanup_step==ASR_MIC_FINITE_CLEANUP_NEED_STOP&&!v.release_allowed);
  MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(RESET),++f.now,&noticket),RC(BUSY));}
 {unsigned k;for(k=0;k<5;k++) {
   init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture_prepare(&f);bad=f.facts;
   if(k==0)bad.source_count--;
   if(k==1)bad.drop_count=1;
   if(k==2)bad.axis_crc32^=1;
   if(k==3)bad.period.capture_epoch++;
   if(k==4)bad.error_mask=4;
   MUST(asr_mic_finite_session_capture(&f.session,&f.id,&bad,++f.now),RC(CONFLICT));v=view(&f);
   CHECK(v.first_error_reason==(k<2?R(COUNTS):k==2?R(CRC):k==3?R(PROTOCOL):R(SOURCE)) && !v.record_sealed);
  }}
 {unsigned k;for(k=0;k<5;k++) {
   struct asr_mic_finite_ticket t;init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);t=copy_prepared(&f);bad=f.facts;
   if(k==0)bad.cpu_crc32^=1;
   if(k==1)bad.invalid_words=1;
   if(k==2)bad.guard_errors=1;
   if(k==3)bad.archive_bytes--;
   if(k==4)bad.period.lease_refs=1;
   MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&bad,++f.now),RC(CONFLICT));v=view(&f);
   CHECK(v.first_error_reason==(k==0?R(CRC):(k==1||k==2)?R(FORMAT):k==3?R(COUNTS):R(PROTOCOL)) && !v.record_sealed);
  }}
 printf("PASS session evidence\n");
}
static void cancel_offline(void) {
 struct fixture f;struct asr_mic_finite_ticket t,out;struct asr_mic_finite_view v;
 init(&f,2,1000);t=claim(&f,A(CONFIG));
 MUST(asr_mic_finite_session_cancel(&f.session,&f.id,++f.now),RC(OK));
 MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(STOP),f.now,&out),RC(BUSY));
 MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&f.facts,++f.now),RC(OK));v=view(&f);
 CHECK(v.first_trigger==ASR_MIC_FINITE_TRIGGER_CANCEL&&!v.record_sealed&&v.first_error_reason==R(NONE));
 cleanup(&f);MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);CHECK(v.result==RES(CANCELLED)&&!v.record_published);
 init(&f,2,100);t=claim(&f,A(CONFIG));MUST(asr_mic_finite_session_cancel(&f.session,&f.id,++f.now),RC(OK));v=view(&f);f.now=v.cleanup_deadline_ns;
 MUST(asr_mic_finite_session_tick(&f.session,f.now),RC(OFFLINE));v=view(&f);CHECK(v.result==RES(OFFLINE)&&v.device_offline&&v.inflight_serial==t.serial&&!v.release_allowed);
 MUST(asr_mic_finite_session_complete(&f.session,&t,O(SKIPPED),R(NONE),0,NULL,++f.now),RC(OK));
 cleanup(&f);v=view(&f);CHECK(v.result==RES(OFFLINE)&&v.device_offline&&v.resources_released&&!v.record_published);
 MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(TERMINAL));
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);copy_and_seal(&f);cleanup(&f);
 v=view(&f);CHECK(v.phase==PH(PUBLISH_READY)&&v.resources_released);
 MUST(asr_mic_finite_session_cancel(&f.session,&f.id,++f.now),RC(OK));v=view(&f);
 CHECK(v.phase==PH(PUBLISH_READY)&&v.resources_released&&!v.record_published);
 MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);CHECK(v.result==RES(CANCELLED));
 init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);copy_and_seal(&f);cleanup(&f);
 MUST(asr_mic_finite_session_fail(&f.session,&f.id,R(DMA),99,++f.now),RC(OK));v=view(&f);
 CHECK(v.phase==PH(PUBLISH_READY)&&v.resources_released);
 MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);CHECK(v.result==RES(ERROR)&&v.first_error_reason==R(DMA));
 init(&f,2,10000);
 MUST(asr_audio_period_close(&f.period,f.now),PR(OK));
 MUST(asr_audio_period_tick(&f.period,f.now+10000),PR(OK));snapshot(&f);f.now+=10000;
 MUST(asr_mic_finite_session_capture(&f.session,&f.id,&f.facts,f.now),RC(OFFLINE));v=view(&f);
 CHECK(v.result==RES(OFFLINE)&&v.device_offline&&!v.record_published);
 {unsigned outcome;
  for(outcome=O(OK);outcome<=O(SKIPPED);outcome+=2) {
   init(&f,2,10000);configure(&f);prepare(&f);issue_and_start(&f);capture(&f);t=claim(&f,A(COPY));
   MUST(asr_mic_finite_session_cancel(&f.session,&f.id,++f.now),RC(OK));
   MUST(asr_mic_finite_session_claim(&f.session,&f.id,A(STOP),f.now,&out),RC(BUSY));
   MUST(asr_mic_finite_session_complete(&f.session,&t,outcome,R(NONE),0,outcome==O(OK)?&f.facts:NULL,++f.now),RC(OK));
   v=view(&f);CHECK(!v.record_sealed&&v.first_error_reason==R(NONE)&&v.first_trigger==ASR_MIC_FINITE_TRIGGER_CANCEL);
   cleanup(&f);MUST(asr_mic_finite_session_publish(&f.session,&f.id,++f.now),RC(OK));v=view(&f);CHECK(v.result==RES(CANCELLED));
  }
 }
 {unsigned k;for(k=0;k<2;k++) {
   init(&f,2,100000);t=claim(&f,A(CONFIG));
   MUST(asr_audio_period_close(&f.period,f.now),PR(OK));f.now+=10000;
   MUST(asr_audio_period_tick(&f.period,f.now),PR(OK));snapshot(&f);
   if(k==0) MUST(asr_mic_finite_session_complete(&f.session,&t,O(FAILED),R(DMA),91,&f.facts,f.now),RC(OK));
   else {f.facts.error_mask=4;MUST(asr_mic_finite_session_complete(&f.session,&t,O(OK),R(NONE),0,&f.facts,f.now),RC(CONFLICT));}
   v=view(&f);CHECK(v.result==RES(OFFLINE)&&v.first_error_reason==(k==0?R(DMA):R(SOURCE))&&!v.record_published);
  }}
 init(&f,2,100000);configure(&f);prepare(&f);issue_and_start(&f);
 MUST(asr_audio_period_close(&f.period,f.now),PR(OK));f.now+=10000;
 MUST(asr_audio_period_tick(&f.period,f.now),PR(OK));snapshot(&f);f.facts.error_mask=4;
 MUST(asr_mic_finite_session_capture(&f.session,&f.id,&f.facts,f.now),RC(CONFLICT));v=view(&f);
 CHECK(v.result==RES(OFFLINE)&&v.first_error_reason==R(SOURCE)&&!v.record_published);
 printf("PASS session cancel offline\n");
}
int main(void) {healthy(2);healthy(64);identities();deadline();evidence();cancel_offline();puts("PASS session ALL");return 0;}
