#!/usr/bin/env python3
"""Run independent M6 control simulations with isolated, hashed evidence."""
import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output-dir', required=True, type=pathlib.Path)
    p.add_argument('--iverilog', default='iverilog')
    p.add_argument('--vvp', default='vvp')
    p.add_argument('--profile', type=pathlib.Path, default=ROOT/'configs/verification/m6_control_synthetic.json')
    p.add_argument('--leaf-only', action='store_true')
    args = p.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    cases = [
        ('s01', 'tb_axil_frontend', [ROOT/'pl/rtl/control/axil_frontend.sv', ROOT/'pl/tb/control/tb_axil_frontend.sv']),
        ('s05', 'tb_event_irq', [ROOT/'pl/rtl/control/event_irq.sv', ROOT/'pl/tb/control/tb_event_irq.sv']),
    ]
    records = []
    def run(command, marker=None):
        command = list(map(str, command))
        try:
            r = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=60)
            output, code = r.stdout, r.returncode
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or ''
            if isinstance(output, bytes):
                output = output.decode(errors='replace')
            output += '\nTIMEOUT after 60 seconds\n'
            code = 124
        except OSError as exc:
            output, code = str(exc) + '\n', 127
        if code == 0 and marker and marker not in output:
            output += f'\nFAIL missing required marker: {marker}\n'
            code = 1
        print(output, end='')
        return {'command': command, 'exit_code': code, 'required_marker': marker, 'output': output}
    profile = args.profile.resolve()
    generator = ROOT/'scripts/model_preparation/generate_m6_control_profile.py'
    generated = out/'generated'
    rec = {'case': 'profile', 'profile_sha256': hashlib.sha256(profile.read_bytes()).hexdigest(),
           'steps': [run([sys.executable, generator, '--profile', profile, '--output-dir', generated])]}
    records.append(rec)
    if rec['steps'][0]['exit_code'] == 0:
        package = generated/'m6_control_params_pkg.sv'
        cases.append(('s06', 'tb_control_counters', [package, ROOT/'pl/rtl/control/control_counters.sv', ROOT/'pl/tb/control/tb_control_counters.sv']))
        if not args.leaf_only:
            rtl = ROOT/'pl/rtl/control'
            cases.append(('integrated', 'tb_control_top', [package, *sorted(rtl.glob('*.sv')), ROOT/'pl/tb/control/tb_control_top.sv']))
    for name, top, sources in cases:
        binary = out/(name+'.vvp')
        rec = {'case': name, 'sources_sha256': {str(s): hashlib.sha256(s.read_bytes()).hexdigest() for s in sources}, 'steps': []}
        marker = {'s01': 'PASS S01:', 's05': 'PASS S05:', 's06': 'PASS S06:', 'integrated': 'PASS T-CTRL integrated:'}[name]
        for index, command in enumerate([[args.iverilog, '-g2012', '-s', top, '-o', binary, *sources], [args.vvp, binary]]):
            step = run(command, marker if index == 1 else None)
            rec['steps'].append(step)
            if step['exit_code']:
                break
        records.append(rec)
    (out/'results.json').write_text(json.dumps(records, indent=2)+'\n', encoding='utf-8')
    return int(any(step['exit_code'] for rec in records for step in rec['steps']))

if __name__ == '__main__':
    sys.exit(main())


