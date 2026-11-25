#define _POSIX_C_SOURCE 200809L
/* Independent P3-004 test-only async ABI client. Never accesses DMA registers. */
#include "asr_m6_async_test.h"
#include "asr_completion.h"
#include <errno.h>
#include <ctype.h>
#include <fcntl.h>
#include <inttypes.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#define DEVICE "/dev/asr-m6-async-test"
#define INIT(x) do { memset(&(x),0,sizeof(x)); (x).size=sizeof(x); (x).version=ASR_M6_ASYNC_VERSION; } while(0)
_Static_assert(sizeof(struct asr_m6_async_start)==24,"START ABI size");
_Static_assert(sizeof(struct asr_m6_async_token)==16,"token ABI size");
_Static_assert(sizeof(struct asr_m6_async_gate)==24,"gate ABI size");
static const char *run_id;
static uint64_t previous_token,previous_epoch;
static void fail(const char *msg) {
 int saved=errno;const unsigned char *p=(const unsigned char *)msg;
 fprintf(stderr,"ASR_P3004_M6_ASYNC %s FAIL stage=",run_id?run_id:"unknown");
 for(;*p;p++)fputc(isalnum(*p)?*p:'_',stderr);
 fprintf(stderr," errno=%d\n",saved);exit(1);
}
static void check(int ok,const char *msg) { if(!ok) fail(msg); }
static int opendev(void) { int fd=open(DEVICE,O_RDWR|O_CLOEXEC);if(fd<0)fail("open async test device");return fd; }
static uint64_t start_job(int fd,unsigned scenario)
{
 struct asr_m6_async_start a;INIT(a);a.scenario=scenario;
 if(ioctl(fd,ASR_M6_ASYNC_IOC_START,&a)<0)fail("START");
 check(a.token!=0,"nonzero token");return a.token;
}
static void close_checked(int fd) { if(close(fd))fail("close"); }
static void cancel_job(int fd,uint64_t token)
{
 struct asr_m6_async_token a;INIT(a);a.token=token;
 if(ioctl(fd,ASR_M6_ASYNC_IOC_CANCEL,&a)<0)fail("CANCEL");
}
static void open_gate(int fd,uint64_t token,unsigned mask)
{
 struct asr_m6_async_gate a;INIT(a);a.token=token;a.mask=mask;
 if(ioctl(fd,ASR_M6_ASYNC_IOC_OPEN_GATE,&a)<0)fail("OPEN_GATE");
}
_Static_assert(sizeof(struct asr_m6_async_status)==288,"QUERY ABI size");
_Static_assert(_IOC_TYPE(ASR_M6_ASYNC_IOC_START)==ASR_M6_ASYNC_MAGIC && _IOC_NR(ASR_M6_ASYNC_IOC_START)==0 && _IOC_SIZE(ASR_M6_ASYNC_IOC_START)==24 && _IOC_DIR(ASR_M6_ASYNC_IOC_START)==(_IOC_READ|_IOC_WRITE),"START ioctl ABI");
_Static_assert(_IOC_TYPE(ASR_M6_ASYNC_IOC_QUERY)==ASR_M6_ASYNC_MAGIC && _IOC_NR(ASR_M6_ASYNC_IOC_QUERY)==1 && _IOC_SIZE(ASR_M6_ASYNC_IOC_QUERY)==288 && _IOC_DIR(ASR_M6_ASYNC_IOC_QUERY)==(_IOC_READ|_IOC_WRITE),"QUERY ioctl ABI");
_Static_assert(_IOC_TYPE(ASR_M6_ASYNC_IOC_CANCEL)==ASR_M6_ASYNC_MAGIC && _IOC_NR(ASR_M6_ASYNC_IOC_CANCEL)==2 && _IOC_SIZE(ASR_M6_ASYNC_IOC_CANCEL)==16 && _IOC_DIR(ASR_M6_ASYNC_IOC_CANCEL)==_IOC_WRITE,"CANCEL ioctl ABI");
_Static_assert(_IOC_TYPE(ASR_M6_ASYNC_IOC_OPEN_GATE)==ASR_M6_ASYNC_MAGIC && _IOC_NR(ASR_M6_ASYNC_IOC_OPEN_GATE)==3 && _IOC_SIZE(ASR_M6_ASYNC_IOC_OPEN_GATE)==24 && _IOC_DIR(ASR_M6_ASYNC_IOC_OPEN_GATE)==_IOC_WRITE,"OPEN_GATE ioctl ABI");
static struct asr_m6_async_status query(int fd,uint64_t token)
{
 struct asr_m6_async_status a;INIT(a);a.token=token;
 if(ioctl(fd,ASR_M6_ASYNC_IOC_QUERY,&a)<0)fail("QUERY");
 check(a.size==sizeof(a) && a.version==ASR_M6_ASYNC_VERSION && a.token==token && !a.reserved,"QUERY ABI roundtrip");
 return a;
}
static uint64_t now_ms(void)
{
 struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))fail("clock_gettime");
 return (uint64_t)t.tv_sec*1000u+(uint64_t)t.tv_nsec/1000000u;
}
static struct asr_m6_async_status await_bits(int fd,uint64_t token,unsigned wanted,unsigned forbidden,unsigned timeout_ms)
{
 const uint64_t limit=now_ms()+timeout_ms;struct timespec pause={0,10000000};
 struct asr_m6_async_status v;
 do {
  v=query(fd,token);
  if(v.milestones & forbidden){errno=0;fail("unexpected milestone");}
  if((v.milestones & wanted)==wanted)return v;
  if(nanosleep(&pause,NULL) && errno!=EINTR)fail("nanosleep");
 } while(now_ms()<limit);
 fprintf(stderr,"TIMEOUT token=%" PRIu64 " milestones=%08x required=%08x\n",token,v.milestones,wanted);
 errno=ETIMEDOUT;fail("await milestones");return v;
}
static void print_status(const char *name,const struct asr_m6_async_status *v)
{
 printf("TRACE %s token=%" PRIu64 " epoch=%" PRIu64 " seq=%" PRIu64 " scenario=%u phase=%u result=%u reason=%u milestone=%08x gate=%x proof=%x pubs=%u owner_closed=%u output=%u consumable=%u reusable=%u release=%u offline=%u buffers=%u bytes=%u cleanup=%u refs=%u/%u/%u/%u/%u/%u/%u pins=%u callbacks=%u/%u irq=%u late=%" PRIu64 " stale=%" PRIu64 "\n",
  name,(uint64_t)v->token,(uint64_t)v->epoch,(uint64_t)v->change_seq,v->scenario,v->phase,v->result,v->reason,v->milestones,v->gate_mask,v->proof_bits,v->publication_count,v->owner_closed,v->output_valid,v->output_consumable,v->buffers_reusable,v->release_allowed,v->device_offline,v->buffers_live,v->buffer_bytes_live,v->cleanup_done,v->owner_refs,v->callback_refs,v->irq_refs,v->executor_refs,v->recovery_refs,v->timer_refs,v->envelope_refs,v->module_pins,v->callbacks_seen_tx,v->callbacks_seen_rx,v->irq_snapshots,(uint64_t)v->late_events,(uint64_t)v->stale_events);
 printf("TRACE_ID %s work=%u tag=%u tx_cookie=%" PRIu64 " rx_cookie=%" PRIu64 " received=%x captured=%x pending=%x starts=%u tx_issued=%u rx_armed=%u pl_irqs=%u reset=%u reacquires=%u contexts=%u now=%" PRIu64 " job_deadline=%" PRIu64 " recovery_deadline=%" PRIu64 "\n",name,v->work_seq,v->host_tag,(uint64_t)v->tx_cookie,(uint64_t)v->rx_cookie,v->received_mask,v->captured_mask,v->pending_mask,v->starts_issued,v->tx_issued,v->rx_armed,v->pl_irqs,v->reset_count,v->provider_reacquires,v->context_refs,(uint64_t)v->observed_now_ns,(uint64_t)v->job_deadline_ns,(uint64_t)v->recovery_deadline_ns);
 fflush(stdout);
}
static void expect_errno(int rc,int want,const char *name)
{
 if(rc!=-1 || errno!=want){fprintf(stderr,"TRACE errno_check rc=%d actual=%d expected=%d\n",rc,errno,want);fail(name);}
}
static void negative_cases(int owner,int observer,uint64_t token)
{
 struct asr_m6_async_status v;struct asr_m6_async_start s;struct asr_m6_async_token t;struct asr_m6_async_gate g;
 INIT(v);v.token=0;errno=0;expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_QUERY,&v),ENOENT,"zero token QUERY");
 INIT(v);v.token=token+UINT64_C(0x100000000);errno=0;expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_QUERY,&v),ENOENT,"foreign token QUERY");
 INIT(t);t.token=token+UINT64_C(0x100000000);errno=0;expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_CANCEL,&t),ENOENT,"foreign token CANCEL");
 INIT(g);g.token=token+UINT64_C(0x100000000);g.mask=ASR_M6_ASYNC_GATE_EVENT_DELIVERY;errno=0;
 expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_OPEN_GATE,&g),ENOENT,"foreign token OPEN_GATE");
 INIT(g);g.token=token;g.mask=ASR_M6_ASYNC_GATE_RX_ARM;errno=0;
 expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_OPEN_GATE,&g),EINVAL,"forbidden gate");
 INIT(v);v.token=token;v.reserved=1;errno=0;expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_QUERY,&v),EINVAL,"reserved QUERY");
 INIT(v);v.token=token;v.version++;errno=0;expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_QUERY,&v),EINVAL,"version QUERY");
 INIT(s);s.scenario=ASR_M6_ASYNC_SCENARIO_NORMAL;s.flags=1;errno=0;
 expect_errno(ioctl(owner,ASR_M6_ASYNC_IOC_START,&s),EINVAL,"invalid START flags");
 INIT(s);s.scenario=ASR_M6_ASYNC_SCENARIO_NORMAL;s.size--;errno=0;
 expect_errno(ioctl(owner,ASR_M6_ASYNC_IOC_START,&s),EINVAL,"invalid START size");
 errno=0;expect_errno(ioctl(observer,_IO(ASR_M6_ASYNC_MAGIC,99)),ENOTTY,"unknown ioctl");
 INIT(s);s.scenario=ASR_M6_ASYNC_SCENARIO_NORMAL;errno=0;
 expect_errno(ioctl(owner,ASR_M6_ASYNC_IOC_START,&s),EBUSY,"owner second START");
 INIT(s);s.scenario=ASR_M6_ASYNC_SCENARIO_NORMAL;errno=0;
 expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_START,&s),EBUSY,"observer second START");
 puts("PASS ASYNC negative ABI and owner isolation");
}
static void check_no_early(const struct asr_m6_async_status *v,unsigned forbid)
{
 check(!(v->milestones & forbid) && !v->output_valid && !v->output_consumable && !v->publication_count,"pending result and forbidden stages");
 check(v->result==ASR_COMPLETION_RESULT_PENDING && v->buffers_live==2 && v->buffer_bytes_live==192 && !v->release_allowed,"pending buffers remain held");
}
static void check_stopped(const struct asr_m6_async_status *v,unsigned result)
{
 const unsigned must=ASR_M6_ASYNC_M_RECOVERY_ENTERED|ASR_M6_ASYNC_M_DMA_STOPPED|ASR_M6_ASYNC_M_LOCAL_RESET|ASR_M6_ASYNC_M_PUBLISHED;
 check((v->milestones&must)==must && v->result==result && v->publication_count==1 && !v->output_consumable,"single stopped terminal");
 check(v->proof_bits==ASR_COMPLETION_PROOF_ALL && v->release_allowed && !v->guard_failures && !v->auto_gate_opens,"proof and guards");
}
static void short_pause(void)
{
 struct timespec t={0,30000000};while(nanosleep(&t,&t) && errno==EINTR){}
}
static void track_identity(int observer,const struct asr_m6_async_status *v)
{
 if(previous_token){struct asr_m6_async_status old;INIT(old);old.token=previous_token;errno=0;
  expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_QUERY,&old),ENOENT,"retired token QUERY");}
 check(v->token>previous_token && v->epoch>previous_epoch,"fresh token and epoch");
 previous_token=v->token;previous_epoch=v->epoch;
}
static void await_cleanup(int observer,uint64_t token)
{
 struct asr_m6_async_status v;uint64_t limit=now_ms()+15000;
 do {v=query(observer,token);if(v.cleanup_done)break;short_pause();}while(now_ms()<limit);
 print_status("CLEANUP",&v);
 check(v.cleanup_done && (v.milestones&ASR_M6_ASYNC_M_RESOURCES_FREED) && !v.buffers_live && !v.buffer_bytes_live && !v.callback_refs && !v.irq_refs && !v.executor_refs && !v.recovery_refs && !v.timer_refs && !v.envelope_refs && !v.context_refs && !v.module_pins && !v.auto_gate_opens,"final cleanup ledger");
}
static void normal_case(int observer,const char *label)
{
 int owner=opendev();uint64_t token=start_job(owner,ASR_M6_ASYNC_SCENARIO_NORMAL);
 struct asr_m6_async_status v=await_bits(observer,token,ASR_M6_ASYNC_M_PUBLISHED|ASR_M6_ASYNC_M_DMA_STOPPED|ASR_M6_ASYNC_M_LOCAL_RESET,ASR_M6_ASYNC_M_OFFLINE,15000);
 track_identity(observer,&v);print_status(label,&v);
 check(v.result==ASR_COMPLETION_RESULT_SUCCESS && v.publication_count==1 && v.completed_works==2 && v.work_count==2 && v.received_mask==7 && v.reason==ASR_COMPLETION_REASON_NONE && v.starts_issued==2 && v.tx_issued==2 && v.rx_armed==2 && v.provider_reacquires==1,"NORMAL two-work success");
 check(v.output_valid && v.output_consumable && !v.device_offline && !v.guard_failures && !v.auto_gate_opens,"NORMAL output and guards");
 check(v.callbacks_seen_tx>=2 && v.callbacks_seen_rx>=2 && v.irq_snapshots>=2,"NORMAL actual IRQ/callback evidence");
 await_cleanup(observer,token);v=query(observer,token);check(v.owner_refs==1 && !v.owner_closed,"normal owner remains open after cleanup");
 close_checked(owner);v=query(observer,token);check(v.owner_refs==0 && v.owner_closed && v.result==ASR_COMPLETION_RESULT_SUCCESS && v.output_valid && !v.output_consumable && v.publication_count==1,"normal final owner release");
 printf("ASR_P3004_M6_ASYNC %s %s token=%" PRIu64 " works=2 result=1 guards=1 cleanup=1 pass=1\n",run_id,label,token);
}
static void close_case(int observer)
{
 int owner=opendev(),dupfd;uint64_t token=start_job(owner,ASR_M6_ASYNC_SCENARIO_CLOSE_RX_ARMED);
 struct asr_m6_async_status v=await_bits(observer,token,ASR_M6_ASYNC_M_RX_ARMED,ASR_M6_ASYNC_M_START_SEEN|ASR_M6_ASYNC_M_TX_ISSUED,15000);
 track_identity(observer,&v);check_no_early(&v,ASR_M6_ASYNC_M_START_SEEN|ASR_M6_ASYNC_M_TX_ISSUED);
 check((v.gate_mask&ASR_M6_ASYNC_GATE_RX_ARM) && v.rx_armed==1 && !v.starts_issued && !v.tx_issued,"RX arm gate is held");
 negative_cases(owner,observer,token);
 {int extra=opendev();close_checked(extra);v=query(observer,token);check(!v.owner_closed,"closing independent observer does not release owner");}
 /* QUERY arms observer poll. Its bounded timeout must not cancel the work. */
 v=query(observer,token);
 {struct pollfd pfd={observer,POLLIN,0};int rc=poll(&pfd,1,30);check(rc==0,"observer wait expires without job completion");}
 v=query(observer,token);check_no_early(&v,ASR_M6_ASYNC_M_START_SEEN|ASR_M6_ASYNC_M_TX_ISSUED);
 puts("PASS ASYNC bounded observer wait");
 dupfd=dup(owner);if(dupfd<0)fail("dup owner");close_checked(owner);short_pause();
 v=query(observer,token);check(!v.owner_closed && !(v.milestones&ASR_M6_ASYNC_M_OWNER_RELEASED),"nonfinal close does not call release");
 check_no_early(&v,ASR_M6_ASYNC_M_START_SEEN|ASR_M6_ASYNC_M_TX_ISSUED);close_checked(dupfd);
 v=await_bits(observer,token,ASR_M6_ASYNC_M_OWNER_RELEASED|ASR_M6_ASYNC_M_PUBLISHED|ASR_M6_ASYNC_M_DMA_STOPPED|ASR_M6_ASYNC_M_LOCAL_RESET,ASR_M6_ASYNC_M_TX_ISSUED,15000);
 print_status("CLOSE_RX_ARMED",&v);check_stopped(&v,ASR_COMPLETION_RESULT_CANCELLED);
 check(v.owner_closed && v.reason==ASR_COMPLETION_REASON_CLOSE && !v.starts_issued && !v.tx_issued,"real release cancels before START");
 await_cleanup(observer,token);printf("ASR_P3004_M6_ASYNC %s CLOSE_RX_ARMED token=%" PRIu64 " released=1 start=0 tx=0 result=3 reason=10 cleanup=1 pass=1\n",run_id,token);
}
static void cancel_case(int observer)
{
 int owner=opendev();uint64_t token=start_job(owner,ASR_M6_ASYNC_SCENARIO_CANCEL_AFTER_START);
 struct asr_m6_async_status v=await_bits(observer,token,ASR_M6_ASYNC_M_RX_ARMED|ASR_M6_ASYNC_M_START_SEEN,ASR_M6_ASYNC_M_TX_ISSUED,15000);
 track_identity(observer,&v);check_no_early(&v,ASR_M6_ASYNC_M_TX_ISSUED);check((v.gate_mask&ASR_M6_ASYNC_GATE_POST_START) && v.rx_armed==1 && v.starts_issued==1 && !v.tx_issued,"post START gate is held");short_pause();v=query(observer,token);check_no_early(&v,ASR_M6_ASYNC_M_TX_ISSUED);
 cancel_job(observer,token);cancel_job(observer,token);
 v=await_bits(observer,token,ASR_M6_ASYNC_M_PUBLISHED|ASR_M6_ASYNC_M_DMA_STOPPED|ASR_M6_ASYNC_M_LOCAL_RESET,ASR_M6_ASYNC_M_TX_ISSUED,15000);
 print_status("CANCEL_AFTER_START",&v);check_stopped(&v,ASR_COMPLETION_RESULT_CANCELLED);
 check(v.reason==ASR_COMPLETION_REASON_CANCEL && v.starts_issued==1 && !v.tx_issued,"observer cancel after accepted START");
 close_checked(owner);await_cleanup(observer,token);v=query(observer,token);check(v.owner_closed && v.result==ASR_COMPLETION_RESULT_CANCELLED && v.reason==ASR_COMPLETION_REASON_CANCEL && v.publication_count==1,"late owner close preserves cancellation");printf("ASR_P3004_M6_ASYNC %s CANCEL_AFTER_START token=%" PRIu64 " start=1 tx=0 result=3 reason=9 cleanup=1 pass=1\n",run_id,token);
}
static void late_case(int observer)
{
 int owner=opendev();uint64_t token=start_job(owner,ASR_M6_ASYNC_SCENARIO_LATE_DELIVERY);
 struct asr_m6_async_status v=await_bits(observer,token,ASR_M6_ASYNC_M_CALLBACKS_CAPTURED|ASR_M6_ASYNC_M_TX_ISSUED,ASR_M6_ASYNC_M_PUBLISHED,15000);
 track_identity(observer,&v);check((v.gate_mask&ASR_M6_ASYNC_GATE_EVENT_DELIVERY) && v.envelope_refs==3 && v.captured_mask==7 && v.pending_mask==7 && v.received_mask==0 && v.callbacks_seen_tx==1 && v.callbacks_seen_rx==1 && v.irq_snapshots>=1,"three genuine captured facts before delivery");
 check_no_early(&v,ASR_M6_ASYNC_M_PUBLISHED);
 {struct asr_m6_async_gate g;INIT(g);g.token=token;g.mask=ASR_M6_ASYNC_GATE_EVENT_DELIVERY;errno=0;
  expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_OPEN_GATE,&g),EAGAIN,"early event gate");}
 v=query(observer,token);check(v.pending_mask==7 && !v.owner_closed,"early event gate unchanged");close_checked(owner);
 v=await_bits(observer,token,ASR_M6_ASYNC_M_OWNER_RELEASED|ASR_M6_ASYNC_M_PUBLISHED|ASR_M6_ASYNC_M_DMA_STOPPED|ASR_M6_ASYNC_M_LOCAL_RESET|ASR_M6_ASYNC_M_RESOURCES_FREED,ASR_M6_ASYNC_M_OFFLINE,15000);
 print_status("LATE_HELD",&v);check_stopped(&v,ASR_COMPLETION_RESULT_CANCELLED);
 check(v.owner_closed && v.reason==ASR_COMPLETION_REASON_CLOSE && v.pending_mask==7 && v.envelope_refs==3 && v.module_pins==1 && !v.cleanup_done && !v.buffers_live,"scalar envelopes retained after buffer free");
 open_gate(observer,token,ASR_M6_ASYNC_GATE_EVENT_DELIVERY);
 open_gate(observer,token,ASR_M6_ASYNC_GATE_EVENT_DELIVERY);
 v=await_bits(observer,token,ASR_M6_ASYNC_M_RESOURCES_FREED,ASR_M6_ASYNC_M_OFFLINE,15000);
 {uint64_t limit=now_ms()+15000;while(!v.cleanup_done && now_ms()<limit){short_pause();v=query(observer,token);}}
 print_status("LATE_DRAINED",&v);
 check(v.cleanup_done && v.captured_mask==7 && v.received_mask==0 && !v.pending_mask && !v.envelope_refs && !v.context_refs && !v.module_pins && v.late_events==3 && v.result==ASR_COMPLETION_RESULT_CANCELLED && v.publication_count==1 && !v.output_consumable && !v.auto_gate_opens,"late facts preserve terminal and drain refs");
 await_cleanup(observer,token);printf("ASR_P3004_M6_ASYNC %s LATE_DELIVERY token=%" PRIu64 " captured=7 pending_before=7 late=3 publications=1 cleanup=1 pass=1\n",run_id,token);
}
static void offline_case(int observer)
{
 int owner=opendev(),fd;uint64_t token=start_job(owner,ASR_M6_ASYNC_SCENARIO_SUPERVISOR_OFFLINE);
 struct asr_m6_async_start a;
 struct asr_m6_async_status v=await_bits(observer,token,ASR_M6_ASYNC_M_RX_ARMED,ASR_M6_ASYNC_M_START_SEEN|ASR_M6_ASYNC_M_TX_ISSUED,15000);
 track_identity(observer,&v);check_no_early(&v,ASR_M6_ASYNC_M_START_SEEN|ASR_M6_ASYNC_M_TX_ISSUED);
 check((v.gate_mask&ASR_M6_ASYNC_GATE_RX_ARM) && v.rx_armed==1 && !v.starts_issued && !v.tx_issued,"offline RX arm gate held");
 {struct asr_m6_async_gate g;INIT(g);g.token=token;g.mask=ASR_M6_ASYNC_GATE_RECOVERY;errno=0;
  expect_errno(ioctl(observer,ASR_M6_ASYNC_IOC_OPEN_GATE,&g),EAGAIN,"early recovery gate");}
 close_checked(owner);
 v=await_bits(observer,token,ASR_M6_ASYNC_M_OFFLINE|ASR_M6_ASYNC_M_PUBLISHED,ASR_M6_ASYNC_M_DMA_STOPPED|ASR_M6_ASYNC_M_LOCAL_RESET,4000);
 print_status("OFFLINE_HELD",&v);
 check(v.result==ASR_COMPLETION_RESULT_OFFLINE && v.device_offline && v.observed_now_ns>=v.recovery_deadline_ns && (v.gate_mask&ASR_M6_ASYNC_GATE_RECOVERY) && !(v.milestones&ASR_M6_ASYNC_M_RESOURCES_FREED) && v.reason==ASR_COMPLETION_REASON_STOP_TIMEOUT && v.first_trigger==ASR_COMPLETION_REASON_CLOSE && v.publication_count==1 && !v.release_allowed && !v.buffers_reusable && v.buffers_live==2 && v.buffer_bytes_live==192 && !v.cleanup_done && !v.auto_gate_opens,"independent supervisor quarantines before stop proof");
 open_gate(observer,token,ASR_M6_ASYNC_GATE_RECOVERY);
 open_gate(observer,token,ASR_M6_ASYNC_GATE_RECOVERY);
 v=await_bits(observer,token,ASR_M6_ASYNC_M_DMA_STOPPED|ASR_M6_ASYNC_M_LOCAL_RESET|ASR_M6_ASYNC_M_RESOURCES_FREED,0,15000);
 {uint64_t limit=now_ms()+15000;while(!v.cleanup_done && now_ms()<limit){short_pause();v=query(observer,token);}}
 print_status("OFFLINE_DRAINED",&v);
 check(v.result==ASR_COMPLETION_RESULT_OFFLINE && v.device_offline && !v.buffers_reusable && v.release_allowed && v.proof_bits==ASR_COMPLETION_PROOF_ALL && v.publication_count==1 && !v.buffers_live && v.cleanup_done && !v.auto_gate_opens,"late proof permits release but cannot rewrite OFFLINE");
 fd=opendev();INIT(a);a.scenario=ASR_M6_ASYNC_SCENARIO_NORMAL;errno=0;
 expect_errno(ioctl(fd,ASR_M6_ASYNC_IOC_START,&a),ENODEV,"OFFLINE rejects new START");close_checked(fd);
 await_cleanup(observer,token);v=query(observer,token);check(!v.owner_refs && v.owner_closed,"final owner reference released");printf("ASR_P3004_M6_ASYNC %s SUPERVISOR_OFFLINE token=%" PRIu64 " offline_before_gate=1 retained_bytes=192 release_after=1 reusable=0 publications=1 cleanup=1 pass=1\n",run_id,token);
 printf("ASR_P3004_M6_ASYNC %s FINAL_LEDGER coherent_live=0 coherent_bytes=0 callbacks=0 irq=0 executor=0 recovery=0 timer=0 envelopes=0 contexts=0 pins=0 pass=1\n",run_id);
}
int main(int argc,char **argv)
{
 int observer;
 if(argc!=2){fprintf(stderr,"usage: %s <run_id>\n",argv[0]);return 2;}
 run_id=argv[1];setvbuf(stdout,NULL,_IOLBF,0);observer=opendev();
 normal_case(observer,"NORMAL");close_case(observer);normal_case(observer,"RETRY_AFTER_CLOSE");cancel_case(observer);normal_case(observer,"RETRY_AFTER_CANCEL");late_case(observer);offline_case(observer);
 close_checked(observer);printf("ASR_P3004_M6_ASYNC %s PASS\n",run_id);return 0;
}
