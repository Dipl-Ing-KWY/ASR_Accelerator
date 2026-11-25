#!/usr/bin/env python3
"""Offline synthetic PCM24 export oracle. No hardware or recorded MIC input."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import zlib

ROOT=Path(__file__).resolve().parents[2]
EXPORT=ROOT/'ps/app/audio/mic_finite_export.py'
P=4096

def sha(data): return hashlib.sha256(data).hexdigest()
def pcm_sample(i):
    special=(-8388608,-8388607,-1,0,1,8388606,8388607)
    if i%P<len(special): return special[i%P]
    return ((i*1664525+1013904223)&0xffffff)-8388608

def pcm(count): return b''.join(struct.pack('<i',pcm_sample(i)) for i in range(count))

def evidence(raw,mode,epoch='00042'):
    n=2 if mode=='short' else 64
    return {'schema':'mic-finite-evidence-v1','profile':'m1-m5-mic-finite-test-v1',
            'deployable':False,'source_kind':'synthetic','run_id':'SYNTHETIC_01','mode':mode,
            'epoch':epoch,'period_samples':P,'period_count':n,'sample_count':P*n,'valid_bits':24,
            'nominal_sample_rate_hz':48000,'raw_sha256':sha(raw),
            'raw_crc32':f'{zlib.crc32(raw):08x}',
            'synthetic':{'generator_sha256':'a'*64,'case_id':'independent-oracle-01'},'board':None}

def board_evidence(raw):
    count=2*P
    meta=evidence(raw,'short')
    meta['source_kind']='board_mic';meta['synthetic']=None
    board={'archive_schema':'mic-finite-board-archive-v1',
           **{k:True for k in ('transport_pass','cleanup_pass','clock_pass','source_closed','drained',
                'source_snapshot_valid','clock_snapshot_valid','all_dma_complete','guards_ok','safe')},
           'known_signal':'NOT_RUN',
           'hashes':{k:'a'*64 for k in ('profile','bit','bin','dt','module','trace')},
           'error_mask':0,'source_count':str(count),'fifo_push_count':str(count),'drop_count':'0',
           'axis_count':str(count),'axis_packets':2,'source_crc32':meta['raw_crc32'],
           'axis_crc32':meta['raw_crc32'],'callbacks':2,'actual_bytes':str(count*4),'residue_bytes':'0',
           'stop_proofs':31,'dma_buffers':0,'descriptor_refs':0,'lease_refs':0,'context_refs':0,
           'executor_refs':0,'channel_refs':0,
           'clock_data':{'ref_hz':100000000,'window_cycles':100000000,'mclk_edges':12288000,
                         'bclk_edges':3072000,'lrck_edges':48000,'first_sample_ref':'1000',
                         'last_sample_ref':str(1000+round((count-1)*100000000/48000)),
                         'ref_sample_count':str(count),'first_lrck_count':'123',
                         'last_lrck_count':str(123+count-1),'mmcm_locked':True,'clock_fault':0}}
    board['hashes']['provider']='62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b'
    meta['board']=board
    return meta

INJECT = r"""
import os, pathlib, runpy, sys
mode=sys.argv[1]; script=sys.argv[2]; sys.argv=sys.argv[2:]
original_read=pathlib.Path.read_bytes
if mode in ('raw_corrupt','wav_corrupt'):
    def read_bytes(path):
        data=original_read(path)
        target='capture.pcm32le' if mode=='raw_corrupt' else 'capture.wav'
        return bytes([data[0]^1])+data[1:] if path.name==target and data else data
    pathlib.Path.read_bytes=read_bytes
if mode in ('link_fail','cleanup_fail'):
    def fail_link(*args,**kwargs): raise OSError('injected commit failure')
    os.link=fail_link
if mode=='cleanup_fail':
    def fail_unlink(*args,**kwargs): raise OSError('injected cleanup failure')
    pathlib.Path.unlink=fail_unlink
if mode=='after_link_cleanup_fail':
    def fail_unlink(*args,**kwargs): raise OSError('injected post-commit unlink failure')
    os.unlink=fail_unlink
    pathlib.Path.unlink=fail_unlink
runpy.run_path(script,run_name='__main__')
"""

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output-dir',required=True,type=Path)
    ap.add_argument('--export',default=EXPORT,type=Path);args=ap.parse_args()
    export=args.export.resolve();out=args.output_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    report={'scope':'offline synthetic PCM/WAV/export; actual board MIC NOT_RUN','cases':[],
            'test_sha256':sha(Path(__file__).read_bytes()),'python':sys.version}
    if not export.is_file():
        report.update(status='FAIL',error='export CLI missing')
        (out/'results.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');return 1
    report['export_sha256']=sha(export.read_bytes())
    def invoke(name,raw,meta,success,existing=False,raw_json=None,inject=None):
        case=out/name;case.mkdir();source=case/'input.pcm32le';source.write_bytes(raw)
        metadata=case/'evidence.json'
        metadata.write_text(raw_json if raw_json is not None else json.dumps(meta,allow_nan=True)+'\n',encoding='utf-8')
        source_before=sha(source.read_bytes());meta_before=sha(metadata.read_bytes()); dest=case/'output'
        if existing: dest.mkdir();(dest/'sentinel').write_bytes(b'preserve\0\xff')
        if inject:
            cmd=[sys.executable,'-c',INJECT,inject,str(export),str(source),str(metadata),str(dest)]
        else:
            cmd=[sys.executable,str(export),str(source),str(metadata),str(dest)]
        try:
            p=subprocess.run(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                             text=True,errors='replace',timeout=60)
            code,stdout,stderr=p.returncode,p.stdout,p.stderr
        except subprocess.TimeoutExpired as exc:
            code=124;stdout='';stderr='TIMEOUT '+str(exc)
        (case/'stdout.log').write_text(stdout,encoding='utf-8');(case/'stderr.log').write_text(stderr,encoding='utf-8')
        rec={'case':name,'command':cmd,'exit_code':code,'stdout':str((case/'stdout.log').relative_to(out)),
             'stderr':str((case/'stderr.log').relative_to(out))}
        report['cases'].append(rec)
        if sha(source.read_bytes())!=source_before or sha(metadata.read_bytes())!=meta_before:
            raise AssertionError(name+': source or evidence modified')
        if success:
            if code!=0: raise AssertionError(name+': unexpected failure '+stderr)
        else:
            if code==0 or not stderr.strip() or 'PASS: MIC_FINITE_EXPORT' in stdout+stderr:
                raise AssertionError(name+': failed invocation must return nonzero with stderr and no PASS')
            if existing:
                if sorted(p.name for p in dest.iterdir())!=['sentinel'] or (dest/'sentinel').read_bytes()!=b'preserve\0\xff':
                    raise AssertionError(name+': existing directory changed')
            elif (dest/'capture.json').exists(): raise AssertionError(name+': failure published capture.json')
        return dest,rec,stdout
    try:
        for mode,n in [('short',2),('long',64)]:
            count=P*n;raw=pcm(count);meta=evidence(raw,mode)
            dest,rec,stdout=invoke(mode,raw,meta,True)
            marker=f'PASS: MIC_FINITE_EXPORT source=synthetic epoch=42 input_samples={count} raw_bytes={4*count} wav_bytes={44+3*count}'
            if stdout.splitlines()!=[marker]: raise AssertionError(mode+': incorrect success marker')
            if sorted(p.name for p in dest.iterdir())!=['capture.json','capture.pcm32le','capture.wav']:
                raise AssertionError(mode+': output files differ')
            saved=(dest/'capture.pcm32le').read_bytes();wav=(dest/'capture.wav').read_bytes()
            if saved!=raw: raise AssertionError(mode+': raw bytes changed')
            fields=struct.unpack('<4sI4s4sIHHIIHH4sI',wav[:44])
            expected=(b'RIFF',36+3*count,b'WAVE',b'fmt ',16,1,1,48000,144000,3,24,b'data',3*count)
            if fields!=expected or len(wav)!=44+3*count: raise AssertionError(mode+': WAV header or size')
            expected_data=b''.join(raw[i:i+3] for i in range(0,len(raw),4))
            if wav[44:]!=expected_data: raise AssertionError(mode+': WAV payload is not low three bytes')
            decoded=b''.join(wav[i:i+3]+(b'\xff' if wav[i+2]&0x80 else b'\0') for i in range(44,len(wav),3))
            if decoded!=raw: raise AssertionError(mode+': full WAV/PCM roundtrip')
            json_bytes=(dest/'capture.json').read_bytes()
            if not json_bytes.endswith(b'\n'): raise AssertionError(mode+': JSON missing LF')
            result=json.loads(json_bytes);normalized=copy.deepcopy(meta);normalized['epoch']='42'
            expected_json={'schema':'mic-finite-export-v1','deployable':False,'evidence':normalized,
                'raw':{'file':'capture.pcm32le','bytes':4*count,'sha256':sha(raw),'crc32':f'{zlib.crc32(raw):08x}'},
                'wav':{'file':'capture.wav','bytes':44+3*count,'sha256':sha(wav),'encoding':'PCM24LE',
                       'channels':1,'sample_rate_hz':48000,'bits_per_sample':24,'block_align':3,'data_bytes':3*count},
                'clock_derived':None,'validation':{'pcm_sign_extension':True,'wav_roundtrip':True,'hardware_evidence':'NOT_RUN'}}
            if result!=expected_json: raise AssertionError(mode+': JSON provenance/schema mismatch')
            rec.update(raw_sha256=sha(raw),wav_sha256=sha(wav),samples=count)
            print('PASS',mode,'full PCM/WAV/JSON',count)
        raw=pcm(2*P); board=board_evidence(raw)
        dest,rec,stdout=invoke('board_schema_only',raw,board,True)
        marker='PASS: MIC_FINITE_EXPORT source=board_mic epoch=42 input_samples=8192 raw_bytes=32768 wav_bytes=24620'
        if stdout.splitlines()!=[marker]: raise AssertionError('board schema marker')
        result=json.loads((dest/'capture.json').read_bytes()); derived=result['clock_derived']
        clock=board['board']['clock_data']; fs=(2*P-1)*100000000/(int(clock['last_sample_ref'])-int(clock['first_sample_ref']))
        fcfg=(50000000*61)/(3*82.75*256)
        expected_clock={'sample_rate_hz':fs,'lrck_window_rate_hz':48000.0,
                        'ppm_nominal':(fs/48000-1)*1e6,'ppm_configured':(fs/fcfg-1)*1e6,
                        'reference_hz':100000000}
        if set(derived)!=set(expected_clock) or any(not math.isfinite(derived[k]) or abs(derived[k]-v)>1e-7 for k,v in expected_clock.items()):
            raise AssertionError('board schema clock calculation')
        if result['validation']['hardware_evidence']!='ARCHIVED_MANIFEST': raise AssertionError('board schema provenance')
        rec['note']='fabricated schema-only fixture; actual hardware evidence NOT_RUN'
        print('PASS board schema-only (not hardware evidence)')
        base=evidence(raw,'short')
        negatives=[]
        def change(name,key,value):
            m=copy.deepcopy(base);m[key]=value;negatives.append((name,raw,m,None))
        for name,key,val in [('mode','mode','other'),('epoch_zero','epoch','0'),('epoch_numeric','epoch',42),
            ('epoch_negative','epoch','-1'),('epoch_hex','epoch','0x2a'),('epoch_overflow','epoch','18446744073709551616'),
            ('period_count_bool','period_count',True),('period_samples','period_samples',4095),('sample_count','sample_count',8191),
            ('bits','valid_bits',32),('rate','nominal_sample_rate_hz',16000),('deployable','deployable',True),
            ('source_kind','source_kind','unknown'),('profile','profile','wrong'),('extra','unexpected',1),
            ('run_id','run_id','bad!'),('hash','raw_sha256','0'*64),('crc','raw_crc32','0'*8),
            ('uppercase_hash','raw_sha256','A'*64),('synthetic_extra','synthetic',{'generator_sha256':'a'*64,'case_id':'x','extra':1}),
            ('synthetic_null','synthetic',None),('board_in_synthetic','board',{}),('board_incomplete','source_kind','board_mic')]:
            change(name,key,val)
        m=copy.deepcopy(base);del m['epoch'];negatives.append(('missing',raw,m,None))
        negatives.append(('truncated',raw[:-1],base,None))
        bad=b'\0\0\x80\0'+raw[4:]; m=evidence(bad,'short');negatives.append(('invalid_sign',bad,m,None))
        encoded=json.dumps(base);negatives.append(('duplicate_key',raw,base,encoded[:-1]+',"epoch":"42"}'))
        negatives.append(('nan',raw,base,encoded.replace('\"period_count\": 2','\"period_count\": NaN')))
        negatives.append(('infinity',raw,base,encoded.replace('\"sample_count\": 8192','\"sample_count\": Infinity')))
        negatives.append(('negative_infinity',raw,base,encoded.replace('\"sample_count\": 8192','\"sample_count\": -Infinity')))
        negatives.append(('nested_duplicate',raw,base,encoded.replace('\"case_id\": \"independent-oracle-01\"','\"case_id\": \"independent-oracle-01\", \"case_id\": \"x\"')))
        for name,data,meta,raw_json in negatives: invoke(name,data,meta,False,raw_json=raw_json)
        for name,path,value in [
            ('board_unsafe',('safe',),False),('board_fake_bool',('safe',),1),
            ('board_proof',('stop_proofs',),30),('board_leak',('dma_buffers',),1),
            ('board_count',('source_count',),'8191'),('board_crc',('source_crc32',),'00000000'),
            ('board_provider',('hashes','provider'),'0'*64),('board_clock_ratio',('clock_data','bclk_edges'),1),
            ('board_clock_gap',('clock_data','last_lrck_count'),'0'),
            ('board_clock_fault',('clock_data','clock_fault'),1),('board_mmcm_bool',('clock_data','mmcm_locked'),1)]:
            malformed=copy.deepcopy(board); target=malformed['board']
            for key in path[:-1]: target=target[key]
            target[path[-1]]=value
            invoke(name,raw,malformed,False)
        invoke('existing_dir',raw,base,False,existing=True)
        for fault in ('raw_corrupt','wav_corrupt','link_fail','cleanup_fail'):
            dest,_,_=invoke('fault_'+fault,raw,base,False,inject=fault)
            if fault=='cleanup_fail' and (not dest.is_dir() or not any(dest.iterdir())):
                raise AssertionError('cleanup fault did not exercise retained incomplete directory')
            if fault!='cleanup_fail' and dest.exists():
                raise AssertionError(fault+': owned directory not cleaned')
        print('PASS',len(negatives)+12,'negative and no-overwrite cases')
        dest,_,stdout=invoke('fault_after_link_cleanup_fail',raw,base,True,inject='after_link_cleanup_fail')
        expected='PASS: MIC_FINITE_EXPORT source=synthetic epoch=42 input_samples=8192 raw_bytes=32768 wav_bytes=24620'
        if stdout.splitlines()!=[expected] or not (dest/'capture.json').is_file():
            raise AssertionError('post-commit cleanup failure lost successful commit')
        committed=json.loads((dest/'capture.json').read_bytes())
        if (dest/'capture.pcm32le').read_bytes()!=raw or committed['raw']['sha256']!=sha(raw) or committed['wav']['sha256']!=sha((dest/'capture.wav').read_bytes()):
            raise AssertionError('post-commit cleanup failure altered committed data')
        if not (out/'fault_after_link_cleanup_fail'/'stderr.log').read_text(encoding='utf-8').strip():
            raise AssertionError('post-commit cleanup failure missing stderr warning')
        if not (dest/'.capture.json.tmp').is_file():
            raise AssertionError('post-commit cleanup fault did not retain temp file')
        print('PASS 5 readback/commit/cleanup fault injections')
        report['status']='PASS'
    except (AssertionError,OSError,ValueError,KeyError,struct.error) as exc:
        print('FAIL',exc);report.update(status='FAIL',error=str(exc))
    (out/'results.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return 0 if report['status']=='PASS' else 1

if __name__=='__main__': sys.exit(main())
