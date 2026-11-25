#!/usr/bin/env python3
"""P2-004 finite replay independent generated-data oracle; no real recordings."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
P = 4096

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def pcm_value(index):
    # Reproducible broadband content plus exact sign and range boundaries.
    boundaries = (-8388608, -8388607, -1, 0, 1, 8388606, 8388607)
    if index % 4096 < len(boundaries):
        return boundaries[index % 4096]
    x = (index * 1664525 + 1013904223) & 0xffffffff
    return (x & 0xffffff) - 8388608

def reference(index, count):
    # Independent direct double-precision ISO finite sinc/window; zero extension.
    center = index * 3
    radius = 6.0 * 48000.0 / (2.0 * 7600.0)
    total = 0.0
    for n in range(max(0, math.floor(center-radius)), min(count, math.ceil(center+radius)+1)):
        time = n / 48000.0 - index / 16000.0
        if abs(time) >= 6.0 / (2.0 * 7600.0):
            continue
        sinc = 15200.0 if time == 0.0 else math.sin(2*math.pi*7600*time)/(math.pi*time)
        window = 0.5 + 0.5*math.cos(2*math.pi*7600*time/6.0)
        total += (pcm_value(n)/8388608.0)*sinc*window/48000.0
    return total

def positions(count):
    outputs = (count+2)//3
    result = set(range(48)) | set(range(max(0, outputs-48), outputs))
    for source in (P, 2*P, count//2, count-P):
        midpoint=source//3
        result.update(range(max(0, midpoint-24), min(outputs, midpoint+25)))
    return sorted(result)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--binary', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--run-label', default='native host', help='Execution environment label')
    args=parser.parse_args()
    binary=args.binary.resolve()
    out=args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    results={'scope':'P2-004 generated synthetic PCM; actual MIC NOT_RUN', 'run_label':args.run_label,
             'binary':str(binary), 'test_sha256':sha(Path(__file__).resolve()),
             'profile': {'P':P,'valid_bits':24,'input_rate':48000,'output_rate':16000,
                         'cutoff':7600,'num_zeros':6,'max_abs_error':2e-6,'deployable':False},
             'python':sys.version, 'cases':[]}
    if not binary.is_file():
        results['error']='binary missing'; (out/'results.json').write_text(json.dumps(results,indent=2)+'\n'); return 1
    results['binary_sha256']=sha(binary)
    child_env=os.environ.copy()
    runtime_bin=ROOT/'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin'
    if runtime_bin.is_dir():
        child_env['PATH']=str(runtime_bin)+os.pathsep+child_env.get('PATH','')
    def invoke(case, arguments, expected_success, target=None):
        command=[str(binary),*map(str,arguments)]
        try:
            r=subprocess.run(command,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                             text=True,errors='replace',timeout=60,env=child_env)
            code,log=r.returncode,r.stdout
        except subprocess.TimeoutExpired as e:
            log=(e.stdout or b''); log=log.decode(errors='replace') if isinstance(log,bytes) else log
            log+='\nTIMEOUT\n';code=124
        (out/(case+'.log')).write_text(log,encoding='utf-8')
        results['cases'].append({'case':case,'command':command,'exit_code':code,'log':case+'.log'})
        if (code==0)!=expected_success:
            raise AssertionError(f'{case}: unexpected exit {code}: {log}')
        if not expected_success and target is not None and target.exists():
            raise AssertionError(f'{case}: failure created output')
        return log
    try:
        inputs={}
        for mode,n,epoch in [('short',2,1),('long',64,18446744073709551615)]:
            count=n*P
            inp=out/(mode+'.pcm32le'); wave=out/(mode+'.f32le')
            inp.write_bytes(b''.join(struct.pack('<i',pcm_value(i)) for i in range(count)))
            source_sha=sha(inp); inputs[mode]=inp
            log=invoke(mode,[inp,wave,mode,epoch],True)
            output_count=(count+2)//3
            expected=f'PASS: MIC_FINITE_REPLAY epoch={epoch} input_samples={count} output_samples={output_count} releases={n} eof=1'
            if log.splitlines().count(expected)!=1 or sum(line.startswith('PASS: MIC_FINITE_REPLAY') for line in log.splitlines())!=1:
                raise AssertionError(f'{mode}: missing or duplicate exact success event: {log}')
            payload=wave.read_bytes()
            if len(payload)!=4*output_count: raise AssertionError(f'{mode}: output byte count {len(payload)}')
            worst=0.0
            for index in positions(count):
                sample=struct.unpack_from('<f',payload,index*4)[0]
                if not math.isfinite(sample): raise AssertionError(f'{mode}: nonfinite sample {index}')
                error=abs(sample-reference(index,count)); worst=max(worst,error)
                if error>2e-6: raise AssertionError(f'{mode}: sample {index} got {sample}, error {error}')
            if sha(inp)!=source_sha: raise AssertionError(f'{mode}: input modified')
            results['cases'][-1].update({'input_sha256':source_sha,'output_sha256':sha(wave),
                                        'checked_samples':len(positions(count)),'max_abs_error':worst})
            print(f'PASS {mode} samples={output_count} checked={len(positions(count))} max_error={worst:.9g}')
        source=inputs['short']; original=source.read_bytes(); original_sha=sha(source)
        failures=[('short_length',original[:-1],'short','1'),
                  ('long_length',original+b'\0\0\0\0','short','1'),
                  ('empty_input',b'','short','1'),
                  ('mode_length',original,'long','1'),
                  ('bad_sign_positive',b'\0\0\0\xff'+original[4:],'short','1'),
                  ('bad_sign_negative',b'\0\0\x80\0'+original[4:],'short','1')]
        for name,data,mode,epoch in failures:
            inp=out/(name+'.pcm32le');inp.write_bytes(data); before=sha(inp); target=out/(name+'.f32le')
            invoke(name,[inp,target,mode,epoch],False,target)
            if sha(inp)!=before: raise AssertionError(name+': input modified')
        for name,mode,epoch in [('mode','medium','1'),('zero_epoch','short','0'),
                                ('negative_epoch','short','-1'),('plus_epoch','short','+1'),
                                ('epoch_hex','short','0x10'),('epoch_text','short','1x'),
                                ('epoch_space','short',' 1'),
                                ('epoch_overflow','short','18446744073709551616')]:
            target=out/(name+'.f32le'); invoke(name,[source,target,mode,epoch],False,target)
        target=out/'exists.f32le'; sentinel=b'preserve-this-existing-file\x00\xff'; target.write_bytes(sentinel)
        invoke('existing_output',[source,target,'short','1'],False)
        if target.read_bytes()!=sentinel: raise AssertionError('existing output changed')
        invoke('same_path',[source,source,'short','1'],False)
        if sha(source)!=original_sha: raise AssertionError('input overwritten by identical output path')
        missing=out/'missing.pcm32le';target=out/'missing.f32le'
        invoke('missing_input',[missing,target,'short','1'],False,target)
        print('PASS malformed inputs and output preservation')
        results['status']='PASS'
    except (AssertionError,OSError,ValueError) as e:
        print('FAIL',e); results['status']='FAIL';results['error']=str(e)
    (out/'results.json').write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')
    return 0 if results['status']=='PASS' else 1

if __name__=='__main__': sys.exit(main())
