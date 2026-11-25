#!/usr/bin/env python3
"""Run deterministic host-only P3-004 completion reducer verification."""
import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
MARKERS = ['PASS completion permutations', 'PASS completion identities',
           'PASS completion arbitration', 'PASS completion deadlines',
           'PASS completion recovery', 'PASS completion multiwork',
           'PASS completion early and publication races', 'PASS completion input validation', 'PASS completion observation', 'PASS completion ALL']

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', required=True, type=pathlib.Path)
    default_cc = ROOT/'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang.exe' if sys.platform == 'win32' else 'cc'
    parser.add_argument('--cc', default=str(default_cc))
    args = parser.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sources = [ROOT/'ps/driver/asr_completion.h', ROOT/'ps/driver/asr_completion.c',
               ROOT/'tests/dma/mock/test_completion.c', ROOT/'scripts/verification/run_p3_004_completion_tests.py']
    report = {'scope': 'M5.S06 host-only T-DMA-04 subset', 'steps': [], 'sources_sha256': {}}
    def run(command, markers=()):
        command = [str(x) for x in command]
        try:
            p = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=60)
            output, rc = p.stdout, p.returncode
        except subprocess.TimeoutExpired as e:
            output = e.stdout or ''
            if isinstance(output, bytes): output = output.decode(errors='replace')
            output += '\nTIMEOUT after 60 seconds\n'; rc = 124
        except OSError as e:
            output, rc = str(e)+'\n', 127
        missing = [m for m in markers if m not in output]
        if rc == 0 and missing:
            output += '\nMissing required markers: '+', '.join(missing)+'\n'; rc = 1
        print(output, end='')
        report['steps'].append({'command': command, 'exit_code': rc, 'output': output,
                                'required_markers': list(markers)})
        return rc == 0
    missing = [str(x) for x in sources if not x.is_file()]
    if missing:
        report['error'] = 'Missing sources: '+', '.join(missing)
        print(report['error'])
        ok = False
    else:
        report['sources_sha256'] = {str(x.relative_to(ROOT)): hashlib.sha256(x.read_bytes()).hexdigest() for x in sources}
        binary = out/('completion_test.exe' if sys.platform == 'win32' else 'completion_test')
        ok = run([args.cc, '--version'])
        if ok:
            ok = run([args.cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-I', ROOT/'ps/driver',
                      sources[2], sources[1], '-o', binary])
        if ok:
            ok = run([binary], MARKERS)
    (out/'results.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main())
