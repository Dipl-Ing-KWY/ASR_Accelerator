#!/usr/bin/env python3
"""Deterministic host regression for the P3-005 board log oracle; no hardware."""
import argparse
import copy
import pathlib
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROFILE_HASH = '59bb5bfbcb857182ac3a58d7999b7ef87fd4f3fbf4739be0961bcb59dcadfdbc'
RUN = 'MOCK_AUDIO_01'

def period_hex(epoch, seq):
    data = bytearray()
    for i in range(64):
        data.extend((i, seq, epoch + (128 if i & 1 else 0), 255 if i & 1 else 0))
    return data.hex()

def fixture():
    rows = []
    now = [100]
    serials = {}
    def emit(event, **values):
        now[0] += 10
        values['t_ns'] = now[0]
        rows.append(f'ASR_P3005_SG {RUN} {event} ' + ' '.join(f'{k}={v}' for k, v in values.items()))
    def queue(ep,batch,slot,seq,bd):
        emit('QUEUE',epoch=ep,batch=batch,slot=slot,sequence=seq,allocation_generation=slot+1,cookie=ep*10+seq+1,bd_dma=f'0x{bd:x}',payload_dma=f'0x{0x100020+slot*0x200:x}',bytes=256)
    def arm(ep,batch,bd1,bd2,initial):
        emit('ARM',epoch=ep,batch=batch,count=2,cr='0x00025001',sr='0x00000008',curdesc=f'0x{bd1:x}',taildesc=f'0x{bd2:x}',head_bd=f'0x{bd1:x}',tail_bd=f'0x{bd2:x}',source_status='0xf5500010',initial_source=initial)
    def go(ep):
        control='0x00004024' if ep==1 else '0x00008014'
        emit('GO_ISSUE',epoch=ep,control=control)
        emit('GO',epoch=ep,control=control,before='0xf5500010',accepted='0xf55000a2')
    def callback(ep,batch,slot,seq):
        emit('CALLBACK',epoch=ep,batch=batch,slot=slot,sequence=seq,cookie=ep*10+seq+1,valid=1,result=0,residue=0,actual=256,tx_status=0,cr='0x00025001',sr='0x0000000a',core_rc=0,capture_ns=now[0])
    def acquire(ep,batch,slot,seq,serial):
        serials[(ep,seq)]=serial
        emit('ACQUIRE',epoch=ep,batch=batch,slot=slot,sequence=seq,lease_serial=serial,first_sample_index=seq*64,sample_count=64,bytes=256,valid_bits=24,metadata_hz=48000,payload_match=1,guard_match=1)
        emit('DATA',epoch=ep,batch=batch,slot=slot,sequence=seq,lease_serial=serial,offset=0,bytes=256,hex=period_hex(ep,seq))
        for side,offset in [('pre',0),('post',288)]:
            emit('GUARD',epoch=ep,batch=batch,slot=slot,sequence=seq,lease_serial=serial,side=side,offset=offset,bytes=32,hex=f'{160+slot:02x}'*32)
    def release(ep,slot,seq):emit('RELEASE',epoch=ep,slot=slot,sequence=seq,lease_serial=serials[(ep,seq)],core_rc=0)
    def barrier(ep,batch,tail):emit('BARRIER',epoch=ep,batch=batch,callbacks=2,cr='0x00025001',sr='0x0000000a',curdesc='0x1000',taildesc=f'0x{tail:x}',irq_synced=1,callbacks_synced=1,context_active=0,descriptor_refs=0,lease_refs=1)
    def held(point):
        emit('HOLD',point=point,held_epoch=1,held_sequence=0,slot=0,lease_serial=1,held_match=1,guard_match=1,unused_match=1)
        emit('HELD_DATA',point=point,epoch=1,slot=0,sequence=0,lease_serial=1,offset=0,bytes=256,hex=period_hex(1,0))
    def reset(ep):emit('RESET',epoch=ep,initial=int(ep==0),before='0xf5500010',asserted='0xf5500011',released='0xf5500010',dma_stopped=1)
    def stop(ep):
        emit('SOURCE_STOP',epoch=ep,status='0xf5500090')
        emit('STOP_RAW',epoch=ep,terminate_rc=0,cr='0x00005000',sr='0x00000009')
        reset(ep)
        emit('STOP',epoch=ep,terminate_rc=0,cr='0x00005000',sr='0x00000009',irq_synced=1,callbacks_synced=1,context_active=0,source_status='0xf5500010',proofs=31,core_phase=0 if ep==1 else 5,lease_refs=1 if ep==1 else 0,release_allowed=0 if ep==1 else 1)
    emit('CONFIG',profile_sha256=PROFILE_HASH,provider_sha256='62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b',kernel='6.12.40-xilinx-g31626ef92ff1',provider='xilinx-vdma',provider_of='/dma@40410000',firmware_name='navigator_audio_sg_probe.bin',build_id='0xf5000501',dma_base='0x40410000',gpio_base='0x43c20000',linux_irq=48,dt_spi=32,p=64,n=4,valid_bits=24,metadata_hz=48000,allocation_bytes=1280)
    reset(0);emit('UNUSED',point='initial',slot=3,offset=0,bytes=320,hex='a3'*320)
    queue(1,1,0,0,0x1000);queue(1,1,1,1,0x1040);arm(1,1,0x1000,0x1040,1);go(1)
    for slot,seq,serial in [(0,0,1),(1,1,2)]:callback(1,1,slot,seq);acquire(1,1,slot,seq,serial)
    release(1,1,1)
    st=0xf5500000+2+32+128+128*256+2*131072
    for _ in range(2):
        now[0] += 1000000
        emit('BACKPRESSURE',epoch=1,status=f'0x{st:08x}',beats=128,packets=2,callbacks=2,held_slot=0,held_match=1,unused_slot=3,unused_match=1)
    barrier(1,1,0x1040);emit('QUEUE_REJECT',epoch=1,slot=0,rc=5)
    queue(1,2,1,2,0x1080);queue(1,2,2,3,0x10c0);arm(1,2,0x1080,0x10c0,0)
    for slot,seq,serial in [(1,2,3),(2,3,4)]:callback(1,2,slot,seq);acquire(1,2,slot,seq,serial);release(1,slot,seq)
    emit('DONE',epoch=1,status='0xf5590094');barrier(1,2,0x10c0);held('after_e1_b');stop(1);held('after_e1_reset');emit('REACQUIRE',same_device=1,cr='0x00005000',sr='0x00000009')
    queue(2,3,1,0,0x1100);queue(2,3,2,1,0x1140);arm(2,3,0x1100,0x1140,1);go(2)
    for slot,seq,serial in [(1,0,5),(2,1,6)]:callback(2,3,slot,seq);acquire(2,3,slot,seq,serial);release(2,slot,seq)
    emit('DONE',epoch=2,status='0xf5548094');barrier(2,3,0x1140);held('after_e2_data');emit('UNUSED',point='final',slot=3,offset=0,bytes=320,hex='a3'*320);release(1,0,0);stop(2)
    emit('CLEANUP',safe=1,core_closed=1,release_allowed=1,buffers=0,coherent_bytes=0,descriptor_refs=0,lease_refs=0,context_refs=0,executor_refs=0,channel_refs=0)
    emit('RESULT',result='PASS',stage='done',error=0,safe=1,periods=6,bytes=1536,deployable=0)
    return rows

def main():
    p=argparse.ArgumentParser();p.add_argument('--awk',default='awk');p.add_argument('--sh',default='sh');a=p.parse_args()
    base=fixture()
    cases={'valid':(base,True),
           'missing_payload':([x for x in base if not (' DATA ' in x and 'epoch=1 batch=1 slot=0 ' in x)],False),
           'duplicate_payload':(base+[next(x for x in base if ' DATA ' in x)],False),
           'bad_payload':([x.replace(period_hex(1,0), 'ff'+period_hex(1,0)[2:],1) if ' DATA ' in x and 'epoch=1 batch=1 slot=0 ' in x else x for x in base],False),
           'bad_guard':([x.replace('hex=a0'*0, 'hex=a0'*0) for x in base],True),
           'lost_backpressure':([x for x in base if ' BACKPRESSURE ' not in x],False),
           'wrong_stop':([x.replace('terminate_rc=0','terminate_rc=1') for x in base],False),
           'wrong_sequence':([x.replace('sequence=3','sequence=9',1) if ' QUEUE ' in x else x for x in base],False)}
    cases.update({
        'missing_done':([x for x in base if not (' DONE ' in x and 'epoch=1 ' in x)],False),
        'wrong_done':([x.replace('status=0xf5590094','status=0xf5590090') if ' DONE ' in x else x for x in base],False),
        'missing_go_issue':([x for x in base if not (' GO_ISSUE ' in x and 'epoch=1 ' in x)],False),
        'bad_go_issue':([x.replace('control=0x00004024','control=0x00004020') if ' GO_ISSUE ' in x else x for x in base],False),
        'extra_go':(base+[next(x for x in base if ' GO ' in x)],False),
        'bad_barrier':([x.replace('irq_synced=1','irq_synced=0') if ' BARRIER ' in x else x for x in base],False),
        'missing_source_stop':([x for x in base if ' SOURCE_STOP ' not in x],False),
        'busy_source_stop':([x.replace('status=0xf5500090','status=0xf5500092') if ' SOURCE_STOP ' in x else x for x in base],False),
        'bad_dma_mode':([x.replace('sr=0x00000009','sr=0x00000001') if ' STOP ' in x else x for x in base],False),
        'bad_irq_pending':([x.replace('sr=0x00000009','sr=0x00001009') if ' STOP ' in x else x for x in base],False),
        'wrong_bd':([x.replace('bd_dma=0x1040','bd_dma=0x1000') if ' QUEUE ' in x else x for x in base],False),
        'bad_held':([x.replace(period_hex(1,0),'ff'+period_hex(1,0)[2:]) if ' HELD_DATA ' in x else x for x in base],False),
        'bad_unused':([x.replace('hex=a3','hex=00',1) if ' UNUSED ' in x else x for x in base],False),
        'bad_ledger':([x.replace('buffers=0','buffers=1') if ' CLEANUP ' in x else x for x in base],False),
        'unknown_event':(base+['ASR_P3005_SG '+RUN+' UNEXPECTED t_ns=9999999'],False),
    })
    # Batch 2 may complete before software prints its ARM readback.
    fast=copy.copy(base)
    arm_index=next(i for i,x in enumerate(fast) if ' ARM ' in x and 'batch=2 ' in x)
    arm_time=int(fast[arm_index].rsplit('t_ns=',1)[1])
    callbacks=[x for x in fast if ' CALLBACK ' in x and 'epoch=1 batch=2 ' in x]
    fast=[x for x in fast if x not in callbacks]
    arm_index=next(i for i,x in enumerate(fast) if ' ARM ' in x and 'batch=2 ' in x)
    for n,row in enumerate(callbacks):
        fast.insert(arm_index+n,row.rsplit('capture_ns=',1)[0]+'capture_ns='+str(arm_time-3+n)+' t_ns='+str(arm_time-2+n))
    cases['fast_second_batch']=(fast,True)
    # Callback capture can precede the post-write GO readback log.
    fast_go=copy.copy(base)
    issue=next(x for x in fast_go if ' GO_ISSUE ' in x and 'epoch=1 ' in x)
    issue_time=int(issue.rsplit('t_ns=',1)[1])
    callback_row=next(x for x in fast_go if ' CALLBACK ' in x and 'epoch=1 batch=1 slot=0 ' in x)
    fast_go.remove(callback_row)
    go_index=next(i for i,x in enumerate(fast_go) if ' GO ' in x and 'epoch=1 ' in x)
    fast_go.insert(go_index,callback_row.rsplit('capture_ns=',1)[0]+'capture_ns='+str(issue_time+1)+' t_ns='+str(issue_time+2))
    cases['fast_go_callback']=(fast_go,True)
    early=copy.copy(fast_go)
    early[go_index]=early[go_index].replace('capture_ns='+str(issue_time+1),'capture_ns='+str(issue_time-1))
    cases['callback_before_go_issue']=(early,False)
    # Deliberately corrupt a guard byte without affecting any payload.
    cases['bad_guard']=([x.replace('hex=a0','hex=ff',1) if ' GUARD ' in x and 'slot=0 ' in x else x for x in base],False)
    with tempfile.TemporaryDirectory() as td:
        for name,(rows,want) in cases.items():
            path=pathlib.Path(td)/(name+'.log');path.write_text('\n'.join(rows)+'\n',encoding='ascii')
            result=subprocess.run([a.awk,'-v',f'run={RUN}','-v',f'profile_hash={PROFILE_HASH}','-f',str(HERE/'check_p3_005_audio_sg.awk'),str(path)],capture_output=True,text=True)
            print(name, 'PASS' if (result.returncode==0)==want else 'FAIL',result.stdout.strip())
            if (result.returncode==0)!=want: return 1
        # Exercise the exact runner helpers on host, including the prior literal \n regression.
        runner=(HERE/'run_p3_005_audio_sg_probe.sh').read_text(encoding='ascii')
        fn='irq_count() {'+runner.split('irq_count() {',1)[1].split('\nbefore_count=',1)[0]
        shell=pathlib.Path(td)/'irq.sh';shell.write_text('#!/bin/sh\n'+fn+'\nirq_count 48 "$1"\n',encoding='ascii',newline='\n')
        irq=pathlib.Path(td)/'irq';irq.write_text(' CPU0 CPU1\n 48: 7 11 GIC-0 64 Level xilinx-dma-controller\n',encoding='ascii',newline='\n')
        result=subprocess.run([a.sh,str(shell),str(irq)],capture_output=True,text=True)
        print('irq_count', 'PASS' if result.returncode==0 and result.stdout=='18' else 'FAIL',repr(result.stdout))
        if result.returncode!=0 or result.stdout!='18': return 1
        # The BEGIN/END kmsg sequence verifier must reject a lost record.
        prefix='awk -v begin="$begin_sentinel" -v sentinel="$sentinel" \'\n'
        block=runner.split(prefix,1)[1].split("\n' \"$tmp/kmsg\"",1)[0]
        seq=pathlib.Path(td)/'sequence.awk';seq.write_text(block,encoding='ascii',newline='\n')
        records=['6,100,1000,-;BEGIN_MARK','6,101,1001,-;record','6,102,1002,-;END_MARK']
        for name,rows,want in [('kmsg_contiguous',records,True),('kmsg_gap',[records[0],records[2]],False),('kmsg_no_end',records[:-1],False)]:
            path=pathlib.Path(td)/(name+'.log');path.write_text('\n'.join(rows)+'\n',encoding='ascii',newline='\n')
            result=subprocess.run([a.awk,'-v','begin=BEGIN_MARK','-v','sentinel=END_MARK','-f',str(seq),str(path)],capture_output=True,text=True)
            print(name,'PASS' if (result.returncode==0)==want else 'FAIL')
            if (result.returncode==0)!=want:return 1
    return 0

if __name__=='__main__': raise SystemExit(main())
