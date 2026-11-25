/* Independent deterministic M5.S08 T-DMA-03/04 period tests; no DMA simulation. */
#include "asr_audio_period.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(c) do { if (!(c)) { fprintf(stderr,"FAIL %s:%d: %s\n",__FILE__,__LINE__,#c);exit(1); } } while(0)
#define RC(expr,want) do { int got_=(expr);if(got_!=(want)){fprintf(stderr,"FAIL %s:%d: %s got=%d expected=%d\n",__FILE__,__LINE__,#expr,got_,(want));exit(1);} } while(0)
struct fixture {struct asr_audio_period_state s;struct asr_audio_period_slot slots[3];};
static const struct asr_audio_period_slot_config config[3]={{11,101,16},{22,102,16},{33,103,16}};
static struct asr_audio_period_view view(struct fixture *f)
{struct asr_audio_period_view v;memset(&v,0,sizeof(v));asr_audio_period_observe(&f->s,&v);return v;}
static struct asr_audio_period_slot_view slotview(struct fixture *f,unsigned n)
{struct asr_audio_period_slot_view v;memset(&v,0,sizeof(v));RC(asr_audio_period_observe_slot(&f->s,n,&v),ASR_AUDIO_PERIOD_RC_OK);return v;}
static void init(struct fixture *f)
{
 struct asr_audio_period_cfg c={3,4,16000,24,2,100};
 memset(f,0,sizeof(*f));RC(asr_audio_period_init(&f->s,&c,f->slots,config,100),ASR_AUDIO_PERIOD_RC_OK);
 {struct asr_audio_period_view v=view(f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_STOPPED && v.available_slots==3 && v.release_allowed);}
}
static struct asr_audio_period_id queue(struct fixture *f,unsigned slot,asr_audio_period_u64 cookie)
{
 struct asr_audio_period_id id;memset(&id,0,sizeof(id));
 RC(asr_audio_period_queue(&f->s,slot,102,&id),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_bind_cookie(&f->s,&id,cookie,102),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_device(&f->s,&id,102),ASR_AUDIO_PERIOD_RC_OK);return id;
}
static struct asr_audio_period_event event(struct asr_audio_period_id id,asr_audio_period_u64 cookie)
{struct asr_audio_period_event e;memset(&e,0,sizeof(e));e.id=id;e.cookie=cookie;e.actual_bytes=16;e.outcome=ASR_AUDIO_PERIOD_EVENT_OK;return e;}
static void ordering(void)
{
 struct fixture f;struct asr_audio_period_id ids[3];struct asr_audio_period_event e;struct asr_audio_period_lease l[3];struct asr_audio_period_view v;unsigned i;
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
 ids[0]=queue(&f,2,201);ids[1]=queue(&f,0,202);ids[2]=queue(&f,1,203);
 for(i=0;i<3;i++)CHECK(ids[i].capture_epoch==1 && ids[i].sequence==i);
 RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
 e=event(ids[1],202);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
 e=event(ids[2],203);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
 {struct asr_audio_period_lease sentinel;memset(&l[0],0xa5,sizeof(l[0]));memcpy(&sentinel,&l[0],sizeof(sentinel));RC(asr_audio_period_acquire(&f.s,104,&l[0]),ASR_AUDIO_PERIOD_RC_EMPTY);CHECK(memcmp(&l[0],&sentinel,sizeof(sentinel))==0);}
 e=event(ids[0],201);RC(asr_audio_period_complete(&f.s,&e,105),ASR_AUDIO_PERIOD_RC_OK);
 for(i=0;i<3;i++){
  RC(asr_audio_period_acquire(&f.s,106,&l[i]),ASR_AUDIO_PERIOD_RC_OK);
  CHECK(l[i].key.period.sequence==i && l[i].key.period.slot==ids[i].slot && l[i].key.period.capture_epoch==1);
  CHECK(l[i].buffer_handle==config[ids[i].slot].buffer_handle && l[i].offset_bytes==0 && l[i].length_bytes==16 && l[i].first_sample_index==4*i && l[i].sample_count==4 && l[i].sample_rate_hz==16000 && l[i].valid_bits==24 && l[i].flags==0);
  if(i)CHECK(l[i].key.serial>l[i-1].key.serial);
 }
 v=view(&f);CHECK(v.cpu_owned_slots==3 && v.lease_refs==3 && v.published_periods==3);
 for(i=0;i<3;i++){
  RC(asr_audio_period_retire_descriptor(&f.s,&ids[i],107),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_release(&f.s,&l[i].key,107),ASR_AUDIO_PERIOD_RC_OK);
 }
 v=view(&f);CHECK(v.available_slots==3 && v.descriptor_refs==0 && v.lease_refs==0);
 puts("PASS audio ordering");
}
static void recovery(void)
{
 struct fixture f;struct asr_audio_period_id a,b,newid;struct asr_audio_period_event e;struct asr_audio_period_lease old;struct asr_audio_period_view v;
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,4,101),ASR_AUDIO_PERIOD_RC_OK);
 a=queue(&f,0,301);b=queue(&f,1,302);RC(asr_audio_period_run(&f.s,4,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
 e=event(a,301);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_acquire(&f.s,104,&old),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_invalidate(&f.s,4,ASR_AUDIO_PERIOD_REASON_OVERFLOW,0x42,105),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_RECOVERING && !v.epoch_valid && v.cpu_owned_slots==1 && v.first_reason==ASR_AUDIO_PERIOD_REASON_OVERFLOW && v.raw_status==0x42 && v.recovery_deadline_ns==205);
 e=event(b,302);RC(asr_audio_period_complete(&f.s,&e,106),ASR_AUDIO_PERIOD_RC_STALE);
 /* A previously accepted success can retire its drained descriptor after invalidation. */
 RC(asr_audio_period_retire_descriptor(&f.s,&a,106),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_retire_descriptor(&f.s,&a,106),ASR_AUDIO_PERIOD_RC_DUPLICATE);
 RC(asr_audio_period_stop_proof(&f.s,4,ASR_AUDIO_PERIOD_PROOF_DMA_QUIET,107),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(!v.release_allowed && v.lease_refs==1 && v.descriptor_refs>0);
 RC(asr_audio_period_stop_proof(&f.s,4,ASR_AUDIO_PERIOD_PROOF_ALL,108),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_STOPPED && v.lease_refs==1 && v.cpu_owned_slots==1 && v.descriptor_refs==0);
 RC(asr_audio_period_begin_epoch(&f.s,5,109),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.capture_epoch==5 && v.cpu_owned_slots==1);
 RC(asr_audio_period_release(&f.s,&old.key,110),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_release(&f.s,&old.key,110),ASR_AUDIO_PERIOD_RC_DUPLICATE);
 RC(asr_audio_period_queue(&f.s,0,110,&newid),ASR_AUDIO_PERIOD_RC_OK);CHECK(newid.capture_epoch==5 && newid.sequence==0);
 RC(asr_audio_period_release(&f.s,&old.key,110),ASR_AUDIO_PERIOD_RC_STALE);
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_invalidate(&f.s,1,ASR_AUDIO_PERIOD_REASON_STOP,0,110),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_ALL,210),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_OFFLINE && v.reason==ASR_AUDIO_PERIOD_REASON_STOP_TIMEOUT && v.first_reason==ASR_AUDIO_PERIOD_REASON_STOP && v.release_allowed);
 RC(asr_audio_period_begin_epoch(&f.s,2,211),ASR_AUDIO_PERIOD_RC_OFFLINE);
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_invalidate(&f.s,1,ASR_AUDIO_PERIOD_REASON_DMA,0x77,110),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_tick(&f.s,210),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_OFFLINE && !v.release_allowed);
 RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_ALL,211),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_OFFLINE && v.release_allowed && v.first_reason==ASR_AUDIO_PERIOD_REASON_DMA && v.raw_status==0x77);
 /* Old CPU lease excludes its slot when min_ready requires the full pool. */
 {struct asr_audio_period_cfg c={3,4,16000,24,3,100};
  memset(&f,0,sizeof(f));RC(asr_audio_period_init(&f.s,&c,f.slots,config,100),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
  a=queue(&f,0,301);b=queue(&f,1,302);(void)queue(&f,2,303);
  RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
  e=event(a,301);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_acquire(&f.s,104,&old),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_invalidate(&f.s,1,ASR_AUDIO_PERIOD_REASON_STOP,0,105),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_ALL,106),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_begin_epoch(&f.s,2,107),ASR_AUDIO_PERIOD_RC_BUSY);
  v=view(&f);CHECK(v.capture_epoch==1 && v.lease_refs==1 && !v.release_allowed);
  RC(asr_audio_period_release(&f.s,&old.key,108),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_begin_epoch(&f.s,2,109),ASR_AUDIO_PERIOD_RC_OK);
 }
 /* A returned old lease remains non-reusable until all stop proofs arrive. */
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
 a=queue(&f,0,301);(void)queue(&f,1,302);RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
 e=event(a,301);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_acquire(&f.s,104,&old),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_invalidate(&f.s,1,ASR_AUDIO_PERIOD_REASON_STOP,0,105),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_release(&f.s,&old.key,106),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_RECOVERING && v.lease_refs==0 && v.reusable_slots==0 && !v.release_allowed);
 RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_DMA_QUIET,107),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_DMA_QUIET,107),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_ALL,108),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_STOPPED && v.release_allowed && v.reusable_slots==3);
 /* Close preserves an outstanding lease and prevents restart after full drain. */
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
 a=queue(&f,0,301);(void)queue(&f,1,302);RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
 e=event(a,301);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_acquire(&f.s,104,&old),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_close(&f.s,105),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_ALL,106),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_CLOSED && v.lease_refs==1 && !v.release_allowed && v.reusable_slots==0);
 RC(asr_audio_period_release(&f.s,&old.key,107),ASR_AUDIO_PERIOD_RC_OK);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_CLOSED && v.release_allowed && v.lease_refs==0);
 RC(asr_audio_period_begin_epoch(&f.s,2,108),ASR_AUDIO_PERIOD_RC_CLOSED);
 puts("PASS audio recovery");
}
static void faults(void)
{
 unsigned n;
 for(n=0;n<3;n++){
  struct fixture f;struct asr_audio_period_id a,b;struct asr_audio_period_event e;struct asr_audio_period_lease l;struct asr_audio_period_view v;
  init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
  a=queue(&f,0,301);b=queue(&f,1,302);RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
  e=event(b,302);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
  e=event(a,301);
  if(n==0)e.actual_bytes=15;else if(n==1)e.actual_bytes=17;else {e.outcome=ASR_AUDIO_PERIOD_EVENT_ERROR;e.actual_bytes=0;e.raw_status=0x123;}
  RC(asr_audio_period_complete(&f.s,&e,105),ASR_AUDIO_PERIOD_RC_OK);
  v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_RECOVERING && !v.epoch_valid && v.published_periods==0);
  CHECK(v.first_reason==(n==2?ASR_AUDIO_PERIOD_REASON_DMA:ASR_AUDIO_PERIOD_REASON_LENGTH));
  CHECK(!slotview(&f,b.slot).completion_valid);
  memset(&l,0xa5,sizeof(l));RC(asr_audio_period_acquire(&f.s,106,&l),ASR_AUDIO_PERIOD_RC_BUSY);
  e=event(b,302);RC(asr_audio_period_complete(&f.s,&e,106),ASR_AUDIO_PERIOD_RC_STALE);
  RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_ALL,107),ASR_AUDIO_PERIOD_RC_OK);
  v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_STOPPED && v.cpu_owned_slots==0 && v.descriptor_refs==0 && v.available_slots==3);
 }
 /* Unexpected ABORT is a protocol fault in a healthy running epoch. */
 {struct fixture f;struct asr_audio_period_id a;struct asr_audio_period_event e;struct asr_audio_period_view v;
  init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
  a=queue(&f,0,301);(void)queue(&f,1,302);RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
  e=event(a,301);e.outcome=ASR_AUDIO_PERIOD_EVENT_ABORTED;e.actual_bytes=0;
  RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
  v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_RECOVERING && v.first_reason==ASR_AUDIO_PERIOD_REASON_PROTOCOL);
 }
 puts("PASS audio faults");
}
static void identity(void)
{
 struct fixture f;struct asr_audio_period_id a,b;struct asr_audio_period_event e,bad;struct asr_audio_period_view v;unsigned n;
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
 a=queue(&f,0,301);b=queue(&f,1,302);(void)b;
 RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
 e=event(a,301);
 for(n=0;n<5;n++){
  bad=e;if(n==0)bad.id.capture_epoch++;if(n==1)bad.id.sequence++;if(n==2)bad.id.allocation_generation++;if(n==3)bad.id.slot=2;if(n==4)bad.cookie++;
  RC(asr_audio_period_complete(&f.s,&bad,900),ASR_AUDIO_PERIOD_RC_STALE);
  v=view(&f);CHECK(v.stale_events==n+1 && v.published_periods==0 && v.phase==ASR_AUDIO_PERIOD_PHASE_RUNNING);
 }
 RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
 bad=e;bad.raw_status=99;RC(asr_audio_period_complete(&f.s,&bad,104),ASR_AUDIO_PERIOD_RC_DUPLICATE);
 bad.actual_bytes=15;RC(asr_audio_period_complete(&f.s,&bad,105),ASR_AUDIO_PERIOD_RC_CONFLICT);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_RECOVERING && !v.epoch_valid && v.conflicts==1);
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,2,101),ASR_AUDIO_PERIOD_RC_OK);
 a=queue(&f,0,301);
 e=event(a,301);RC(asr_audio_period_complete(&f.s,&e,103),ASR_AUDIO_PERIOD_RC_CONFLICT);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_RECOVERING && v.first_reason==ASR_AUDIO_PERIOD_REASON_PROTOCOL);
 puts("PASS audio identity");
}
static void proof_subsets(void)
{
 unsigned mask;
 for(mask=0;mask<ASR_AUDIO_PERIOD_PROOF_ALL;mask++){
  struct fixture f;struct asr_audio_period_view v;
  init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
  (void)queue(&f,0,301);(void)queue(&f,1,302);
  RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_invalidate(&f.s,1,ASR_AUDIO_PERIOD_REASON_STOP,0,104),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_stop_proof(&f.s,1,mask,105),ASR_AUDIO_PERIOD_RC_OK);
  v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_RECOVERING && v.stop_proofs==mask && v.descriptor_refs==2 && !v.release_allowed && !v.reusable_slots);
  RC(asr_audio_period_stop_proof(&f.s,1,ASR_AUDIO_PERIOD_PROOF_ALL,106),ASR_AUDIO_PERIOD_RC_OK);
  v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_STOPPED && v.descriptor_refs==0 && v.release_allowed && v.reusable_slots==3);
 }
 puts("PASS audio proof subsets");
}
static void boundaries(void)
{
 struct fixture f;struct asr_audio_period_cfg c={3,4,16000,24,2,100};struct asr_audio_period_slot_config sc[3];struct asr_audio_period_view v1,v2;struct asr_audio_period_id id;
 memset(&f,0,sizeof(f));memcpy(sc,config,sizeof(sc));c.period_samples=0;
 RC(asr_audio_period_init(&f.s,&c,f.slots,sc,100),ASR_AUDIO_PERIOD_RC_INVALID);
 c.period_samples=UINT32_MAX/4u+1u;RC(asr_audio_period_init(&f.s,&c,f.slots,sc,100),ASR_AUDIO_PERIOD_RC_INVALID);
 c.period_samples=4;c.valid_bits=33;RC(asr_audio_period_init(&f.s,&c,f.slots,sc,100),ASR_AUDIO_PERIOD_RC_INVALID);
 c.valid_bits=24;c.min_ready=4;RC(asr_audio_period_init(&f.s,&c,f.slots,sc,100),ASR_AUDIO_PERIOD_RC_INVALID);
 c.min_ready=2;sc[1].buffer_handle=sc[0].buffer_handle;RC(asr_audio_period_init(&f.s,&c,f.slots,sc,100),ASR_AUDIO_PERIOD_RC_INVALID);
 memcpy(sc,config,sizeof(sc));c.period_samples=UINT32_MAX/4u;sc[0].capacity_bytes=sc[1].capacity_bytes=sc[2].capacity_bytes=UINT32_C(0xfffffffc);
 RC(asr_audio_period_init(&f.s,&c,f.slots,sc,100),ASR_AUDIO_PERIOD_RC_OK);
 v1=view(&f);RC(asr_audio_period_init(&f.s,&c,f.slots,sc,100),ASR_AUDIO_PERIOD_RC_BUSY);
 v2=view(&f);CHECK(memcmp(&v1,&v2,sizeof(v1))==0);
 RC(asr_audio_period_begin_epoch(&f.s,UINT64_MAX,101),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_queue(&f.s,0,102,&id),ASR_AUDIO_PERIOD_RC_OK);
 CHECK(id.capture_epoch==UINT64_MAX && id.sequence==0 && id.allocation_generation==101);
 v1=view(&f);RC(asr_audio_period_tick(&f.s,101),ASR_AUDIO_PERIOD_RC_INVALID);v2=view(&f);CHECK(memcmp(&v1,&v2,sizeof(v1))==0);
 RC(asr_audio_period_invalidate(&f.s,UINT64_MAX,ASR_AUDIO_PERIOD_REASON_STOP,0,103),ASR_AUDIO_PERIOD_RC_OK);
 v1=view(&f);RC(asr_audio_period_stop_proof(&f.s,UINT64_MAX,32,104),ASR_AUDIO_PERIOD_RC_INVALID);v2=view(&f);CHECK(memcmp(&v1,&v2,sizeof(v1))==0);
 RC(asr_audio_period_stop_proof(&f.s,UINT64_MAX,0,104),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_stop_proof(&f.s,UINT64_MAX,ASR_AUDIO_PERIOD_PROOF_ALL,104),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_begin_epoch(&f.s,UINT64_MAX,105),ASR_AUDIO_PERIOD_RC_STALE);
 RC(asr_audio_period_tick(&f.s,104),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_begin_epoch(&f.s,0,104),ASR_AUDIO_PERIOD_RC_INVALID);
 /* Recovery deadline addition overflow enters OFFLINE without wrapping. */
 {struct asr_audio_period_cfg c2={3,4,16000,24,2,100};
  memset(&f,0,sizeof(f));RC(asr_audio_period_init(&f.s,&c2,f.slots,config,UINT64_MAX-50),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_begin_epoch(&f.s,1,UINT64_MAX-49),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_invalidate(&f.s,1,ASR_AUDIO_PERIOD_REASON_CLOCK,0x123,UINT64_MAX-48),ASR_AUDIO_PERIOD_RC_OK);
  v1=view(&f);CHECK(v1.phase==ASR_AUDIO_PERIOD_PHASE_OFFLINE && v1.reason==ASR_AUDIO_PERIOD_REASON_COUNTER && v1.first_reason==ASR_AUDIO_PERIOD_REASON_CLOCK && v1.raw_status==0x123);
 }
 /* Ready flags are independent of DEVICE permits and unknown bits fail. */
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
 (void)queue(&f,0,301);(void)queue(&f,1,302);
 RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_DMA_ARMED,103),ASR_AUDIO_PERIOD_RC_BUSY);
 RC(asr_audio_period_run(&f.s,1,8,103),ASR_AUDIO_PERIOD_RC_INVALID);
 RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
 /* Maximum representable 4*P, with two descriptors and no payload allocation. */
 {struct asr_audio_period_cfg c3={3,UINT32_MAX/4u,16000,32,2,100};
  struct asr_audio_period_slot_config large[3]={{11,101,UINT32_C(0xfffffffc)},{22,102,UINT32_C(0xfffffffc)},{33,103,UINT32_C(0xfffffffc)}};
  struct asr_audio_period_id a,b;struct asr_audio_period_event e;struct asr_audio_period_lease l;
  memset(&f,0,sizeof(f));RC(asr_audio_period_init(&f.s,&c3,f.slots,large,100),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
  a=queue(&f,0,301);b=queue(&f,1,302);RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
  e=event(a,301);e.actual_bytes=UINT32_C(0xfffffffc);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
  e=event(b,302);e.actual_bytes=UINT32_C(0xfffffffc);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);
  RC(asr_audio_period_acquire(&f.s,105,&l),ASR_AUDIO_PERIOD_RC_OK);CHECK(l.length_bytes==UINT32_C(0xfffffffc) && l.first_sample_index==0 && l.sample_count==UINT32_MAX/4u);
  RC(asr_audio_period_acquire(&f.s,105,&l),ASR_AUDIO_PERIOD_RC_OK);CHECK(l.length_bytes==UINT32_C(0xfffffffc) && l.first_sample_index==UINT32_MAX/4u);
 }
 puts("PASS audio boundaries");
}
static void exhaustion(void)
{
 struct fixture f;struct asr_audio_period_id ids[3],next,sentinel;struct asr_audio_period_event e;struct asr_audio_period_lease l[3];struct asr_audio_period_view v;unsigned i;
 init(&f);RC(asr_audio_period_begin_epoch(&f.s,1,101),ASR_AUDIO_PERIOD_RC_OK);
 for(i=0;i<3;i++)ids[i]=queue(&f,i,301+i);
 RC(asr_audio_period_run(&f.s,1,ASR_AUDIO_PERIOD_READY_ALL,103),ASR_AUDIO_PERIOD_RC_OK);
 for(i=0;i<3;i++){e=event(ids[i],301+i);RC(asr_audio_period_complete(&f.s,&e,104),ASR_AUDIO_PERIOD_RC_OK);RC(asr_audio_period_acquire(&f.s,104,&l[i]),ASR_AUDIO_PERIOD_RC_OK);}
 v=view(&f);CHECK(v.cpu_owned_slots==3 && v.reusable_slots==0 && v.lease_refs==3 && v.phase==ASR_AUDIO_PERIOD_PHASE_RUNNING);
 memset(&sentinel,0xa5,sizeof(sentinel));next=sentinel;
 RC(asr_audio_period_queue(&f.s,0,105,&next),ASR_AUDIO_PERIOD_RC_BUSY);CHECK(memcmp(&next,&sentinel,sizeof(next))==0);
 {struct asr_audio_period_lease_id bad=l[0].key;bad.serial++;
  RC(asr_audio_period_release(&f.s,&bad,105),ASR_AUDIO_PERIOD_RC_STALE);
  CHECK(slotview(&f,0).state==ASR_AUDIO_PERIOD_SLOT_CPU_OWNED);
  bad=l[0].key;bad.period.allocation_generation++;
  RC(asr_audio_period_release(&f.s,&bad,105),ASR_AUDIO_PERIOD_RC_STALE);
  CHECK(slotview(&f,0).state==ASR_AUDIO_PERIOD_SLOT_CPU_OWNED);
 }
 RC(asr_audio_period_release(&f.s,&l[0].key,105),ASR_AUDIO_PERIOD_RC_OK);
 next=sentinel;RC(asr_audio_period_queue(&f.s,0,105,&next),ASR_AUDIO_PERIOD_RC_BUSY);CHECK(memcmp(&next,&sentinel,sizeof(next))==0);
 v=view(&f);CHECK(v.phase==ASR_AUDIO_PERIOD_PHASE_RUNNING && v.epoch_valid && v.lease_refs==2);
 RC(asr_audio_period_retire_descriptor(&f.s,&ids[0],105),ASR_AUDIO_PERIOD_RC_OK);
 RC(asr_audio_period_retire_descriptor(&f.s,&ids[0],105),ASR_AUDIO_PERIOD_RC_DUPLICATE);
 RC(asr_audio_period_queue(&f.s,0,105,&next),ASR_AUDIO_PERIOD_RC_OK);
 CHECK(next.sequence==3 && next.slot==0 && next.allocation_generation==101);
 CHECK(slotview(&f,1).state==ASR_AUDIO_PERIOD_SLOT_CPU_OWNED && slotview(&f,2).state==ASR_AUDIO_PERIOD_SLOT_CPU_OWNED);
 puts("PASS audio exhaustion");
}
int main(void)
{
 ordering();exhaustion();faults();identity();recovery();proof_subsets();boundaries();
 puts("PASS audio ALL");return 0;
}
