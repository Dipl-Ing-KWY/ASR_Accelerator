#!/usr/bin/env python3
"""P2-004 independent finite audio datapath RTL checks; no board access."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [ROOT/'pl/rtl/audio/i2s_rx.sv', ROOT/'pl/rtl/audio/audio_cdc_fifo.sv',
           ROOT/'pl/rtl/audio/pcm_packetizer.sv', ROOT/'pl/rtl/audio/audio_finite_capture.sv',
           ROOT/'pl/tb/audio/tb_audio_finite_capture.sv']
MARKERS = ['PASS finite boundary', 'PASS finite stall', 'PASS finite abort',
           'PASS finite overflow', 'PASS finite clock', 'PASS finite ALL']

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--iverilog', default='D:/iverilog/bin/iverilog.exe')
    parser.add_argument('--vvp', default='D:/iverilog/bin/vvp.exe')
    args = parser.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    report = {'scope': 'P2-004 finite datapath RTL only; XPM CDC, board and physical MIC NOT_RUN',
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
        missing = [marker for marker in markers if marker not in output]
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
        binary = out/'finite.vvp'
        ok = run('compile',[args.iverilog,'-g2012','-s','tb_audio_finite_capture','-o',binary,*SOURCES])
        if ok: ok = run('simulation',[args.vvp,binary],MARKERS)
        for sample_half, audio_half, sample_phase in ((11, 7, 3), (7, 11, 8)):
            if not ok: break
            suffix = '%d_%d_%d' % (sample_half, audio_half, sample_phase)
            variant = out/('phase_'+suffix+'.vvp')
            ok = run('compile_phase_'+suffix,[args.iverilog,'-g2012','-s','tb_audio_finite_capture',
                     '-Ptb_audio_finite_capture.SAMPLE_HALF=%d' % sample_half,
                     '-Ptb_audio_finite_capture.AUDIO_HALF=%d' % audio_half,
                     '-Ptb_audio_finite_capture.SAMPLE_PHASE=%d' % sample_phase,'-o',variant,*SOURCES])
            if ok: ok = run('simulation_phase_'+suffix,[args.vvp,variant],MARKERS)
        if ok:
            final_binary = out/'final_full.vvp'
            ok = run('compile_final_full',[args.iverilog,'-g2012','-s','tb_finite_final_full','-o',final_binary,*SOURCES])
            if ok: ok = run('simulation_final_full',[args.vvp,final_binary],['PASS finite final-full'])
        if ok:
            free_binary = out/'last_free.vvp'
            ok = run('compile_last_free',[args.iverilog,'-g2012','-s','tb_finite_final_full','-Ptb_finite_final_full.FINITE_LIMIT=18','-o',free_binary,*SOURCES])
            if ok: ok = run('simulation_last_free',[args.vvp,free_binary],['PASS finite last-free'])
    (out/'results.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main())
