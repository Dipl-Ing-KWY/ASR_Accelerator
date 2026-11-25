#!/usr/bin/env python3
"""P2-004 ES8388 I2C initialization RTL tests; no board operation."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [ROOT/'pl/rtl/audio/es8388_capture_init.sv', ROOT/'pl/tb/audio/tb_es8388_capture_init.sv']
MARKERS = ['PASS codec sequence', 'PASS codec settle', 'PASS codec nacks',
           'PASS codec busy timeout', 'PASS codec recovery', 'PASS codec ALL']

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--iverilog', default='D:/iverilog/bin/iverilog.exe')
    parser.add_argument('--vvp', default='D:/iverilog/bin/vvp.exe')
    args = parser.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    report = {'scope': 'P2-004 I2C init RTL functional simulation; physical codec and board NOT_RUN',
              'steps': [], 'sources_sha256': {}}
    def run(label, command, markers=()):
        command = list(map(str, command))
        try:
            proc = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=60)
            output, code = proc.stdout, proc.returncode
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or ''
            if isinstance(output, bytes): output = output.decode(errors='replace')
            output += '\nTIMEOUT after 60 seconds\n'; code = 124
        except OSError as exc:
            output, code = str(exc)+'\n', 127
        missing = [m for m in markers if m not in output]
        if not code and missing:
            output += '\nMissing markers: '+', '.join(missing)+'\n'; code = 1
        (out/(label+'.log')).write_text(output, encoding='utf-8')
        print(output, end='')
        report['steps'].append({'command': command, 'exit_code': code, 'log': label+'.log',
                                'required_markers': list(markers)})
        return code == 0
    missing = [str(p) for p in SOURCES if not p.is_file()]
    if missing:
        report['error'] = 'Missing inputs: '+', '.join(missing)
        print(report['error']); ok = False
    else:
        for p in SOURCES+[Path(__file__).resolve()]:
            report['sources_sha256'][str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
        binary = out/'codec.vvp'
        ok = run('compile',[args.iverilog,'-g2012','-s','tb_es8388_capture_init','-o',binary,*SOURCES])
        if ok: ok = run('simulation',[args.vvp,binary],MARKERS)
        if ok:
            deadline = out/'deadline.vvp'
            ok = run('compile_deadline',[args.iverilog,'-g2012','-s','tb_codec_total','-o',deadline,*SOURCES])
            if ok: ok = run('simulation_deadline',[args.vvp,deadline],['PASS codec deadline 5'])
        if ok:
            tie = out/'deadline_tie.vvp'
            ok = run('compile_deadline_tie',[args.iverilog,'-g2012','-s','tb_codec_total','-Ptb_codec_total.BUS_TIMEOUT=12','-Ptb_codec_total.EXPECTED=2','-o',tie,*SOURCES])
            if ok: ok = run('simulation_deadline_tie',[args.vvp,tie],['PASS codec deadline 2'])
        for mode, deadline in ((1,152), (2,468), (3,8379)):
            if not ok: break
            artifact = out/('collision_%d.vvp' % mode)
            ok = run('compile_collision_%d' % mode,[args.iverilog,'-g2012','-s','tb_es8388_capture_init',
                     '-Ptb_es8388_capture_init.TEST_MODE=%d' % mode,
                     '-Ptb_es8388_capture_init.TOTAL=%d' % deadline,'-o',artifact,*SOURCES])
            if ok: ok = run('simulation_collision_%d' % mode,[args.vvp,artifact],['PASS codec collision %d' % mode])
    (out/'results.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main())
