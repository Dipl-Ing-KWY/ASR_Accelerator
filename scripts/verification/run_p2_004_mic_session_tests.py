#!/usr/bin/env python3
"""P2-004 portable finite session host regression (no hardware)."""
import argparse, hashlib, json, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SOURCES=[ROOT/'ps/driver/asr_audio_period.c',ROOT/'ps/driver/asr_mic_finite_session.c',ROOT/'tests/dma/mock/test_mic_finite_session.c']
MARKERS=['PASS session short', 'PASS session long', 'PASS session identity', 'PASS session deadlines', 'PASS session evidence', 'PASS session cancel offline', 'PASS session ALL']
def main():
 p=argparse.ArgumentParser();p.add_argument('--output-dir',required=True,type=Path);p.add_argument('--cc',default=str(ROOT/'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang.exe'));a=p.parse_args()
 out=a.output_dir.resolve();out.mkdir(parents=True,exist_ok=False);report={'scope':'portable C synthetic executor; actual DMA/IRQ/board NOT_RUN','steps':[],'sha256':{}}
 def run(name,cmd,markers=()):
  cmd=list(map(str,cmd))
  try:
   p=subprocess.run(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace',timeout=60);output=p.stdout;code=p.returncode
  except subprocess.TimeoutExpired as e:
   output=e.stdout or '';output=output.decode(errors='replace') if isinstance(output,bytes) else output;output+='\nTIMEOUT\n';code=124
  except OSError as e: output=str(e)+'\n';code=127
  missing=[m for m in markers if m not in output]
  if code==0 and missing: output+='\nMissing markers: '+', '.join(missing)+'\n';code=1
  (out/(name+'.log')).write_text(output,encoding='utf-8');print(output,end='');report['steps'].append({'command':cmd,'exit_code':code,'log':name+'.log'});return code==0
 missing=[str(x) for x in SOURCES+[ROOT/'ps/driver/asr_mic_finite_session.h'] if not x.is_file()]
 if missing: report['error']='missing: '+', '.join(missing);print(report['error']);ok=False
 else:
  for x in SOURCES+[ROOT/'ps/driver/asr_mic_finite_session.h',ROOT/'ps/driver/asr_audio_period.h',Path(__file__).resolve()]: report['sha256'][str(x.relative_to(ROOT))]=hashlib.sha256(x.read_bytes()).hexdigest()
  binary=out/'session.exe';ok=run('compile',[a.cc,'-std=c11','-Wall','-Wextra','-Werror','-pedantic','-static','-I',ROOT/'ps/driver',*SOURCES,'-o',binary]);
  if ok:ok=run('simulation',[binary],MARKERS)
 report['status']='PASS' if ok else 'FAIL';(out/'results.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');return 0 if ok else 1
if __name__=='__main__':sys.exit(main())
