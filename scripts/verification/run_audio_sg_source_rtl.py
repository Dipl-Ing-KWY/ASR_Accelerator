#!/usr/bin/env python3
"""Run independent synthetic audio SG AXIS source tests (no board action)."""
import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
MARKERS = ['PASS audio source packets', 'PASS audio source backpressure',
           'PASS audio source stop', 'PASS audio source commands', 'PASS audio source reset',
           'PASS audio source ALL']

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output-dir', required=True, type=pathlib.Path)
    p.add_argument('--profile', type=pathlib.Path, default=ROOT/'configs/verification/audio_sg_board_synthetic.json')
    p.add_argument('--iverilog', default='iverilog')
    p.add_argument('--vvp', default='vvp')
    args = p.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    profile = args.profile.resolve()
    gen = ROOT/'scripts/model_preparation/generate_audio_sg_board_profile.py'
    rtl = ROOT/'pl/rtl/integration/audio_sg_synthetic_source.sv'
    tb = ROOT/'pl/tb/integration/tb_audio_sg_source.sv'
    generated = out/'generated'
    package = generated/'audio_sg_board_params_pkg.sv'
    binary = out/'source.vvp'
    report = {'scope': 'P3-005 synthetic AXIS source RTL; real Audio SG/IRQ/board NOT_RUN', 'steps': [], 'sources_sha256': {}}
    def run(cmd, markers=()):
        cmd = list(map(str, cmd))
        try:
            proc = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
            output, code = proc.stdout, proc.returncode
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or ''
            if isinstance(output, bytes): output = output.decode(errors='replace')
            output += '\nTIMEOUT after 60 seconds\n'; code = 124
        except OSError as exc:
            output, code = str(exc)+'\n', 127
        missing = [x for x in markers if x not in output]
        if code == 0 and missing:
            output += '\nMissing required markers: '+', '.join(missing)+'\n'; code = 1
        print(output, end='')
        report['steps'].append({'command': cmd, 'exit_code': code, 'output': output, 'required_markers': list(markers)})
        return code == 0
    missing = [str(x) for x in (profile,gen,rtl,tb) if not x.is_file()]
    if missing:
        report['error'] = 'Missing inputs: '+', '.join(missing);print(report['error']);ok = False
    else:
        report['profile_sha256'] = hashlib.sha256(profile.read_bytes()).hexdigest()
        report['sources_sha256'] = {str(x.relative_to(ROOT)):hashlib.sha256(x.read_bytes()).hexdigest() for x in (gen,rtl,tb,pathlib.Path(__file__).resolve())}
        ok = run([sys.executable,gen,'--profile',profile,'--output-dir',generated])
        if ok:
            report['generated_package_sha256'] = hashlib.sha256(package.read_bytes()).hexdigest()
            ok = run([args.iverilog,'-g2012','-s','tb_audio_sg_source','-o',binary,package,rtl,tb])
        if ok: ok = run([args.vvp,binary],MARKERS)
    (out/'results.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return 0 if ok else 1

if __name__=='__main__': sys.exit(main())
