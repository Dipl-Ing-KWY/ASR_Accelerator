#!/usr/bin/env python3
"""Run independent synthetic P3-004 local AXIS-stub verification."""
import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
MARKERS = ['PASS JOINT full payload', 'PASS JOINT tail keep', 'PASS JOINT cancel held output',
           'PASS JOINT receive cancel and drop', 'PASS JOINT reset stalled output', 'PASS JOINT malformed TLAST fault', 'PASS JOINT final framing errors', 'PASS JOINT reset retry', 'PASS JOINT ALL']

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output-dir', type=pathlib.Path, required=True)
    p.add_argument('--profile', type=pathlib.Path, default=ROOT/'configs/verification/m6_control_synthetic.json')
    p.add_argument('--iverilog', default='iverilog')
    p.add_argument('--vvp', default='vvp')
    args = p.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    profile = args.profile.resolve()
    generator = ROOT/'scripts/model_preparation/generate_m6_control_profile.py'
    rtl = ROOT/'pl/rtl/integration/m6_joint_axis_stub.sv'
    tb = ROOT/'pl/tb/integration/tb_m6_joint_axis_stub.sv'
    wrapper = ROOT/'pl/rtl/integration/navigator_m6_joint_probe.v'
    wrapper_tb = ROOT/'pl/tb/integration/tb_navigator_m6_joint_probe.sv'
    control = sorted((ROOT/'pl/rtl/control').glob('*.sv'))
    generated = out/'generated'
    package = generated/'m6_control_params_pkg.sv'
    binary = out/'joint.vvp'
    results = {'profile_sha256': hashlib.sha256(profile.read_bytes()).hexdigest(),
               'sources_sha256': {str(x): hashlib.sha256(x.read_bytes()).hexdigest() for x in (generator, rtl, tb, wrapper, wrapper_tb, *control)},
               'steps': []}
    def run(command, markers=()):
        command = list(map(str, command))
        try:
            r = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
            output, code = r.stdout, r.returncode
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or ''
            if isinstance(output, bytes): output = output.decode(errors='replace')
            output += '\nTIMEOUT after 60 seconds\n'; code = 124
        except OSError as exc:
            output, code = str(exc)+'\n', 127
        missing = [marker for marker in markers if marker not in output]
        if code == 0 and missing:
            output += '\nMissing required markers: '+', '.join(missing)+'\n'; code = 1
        print(output, end='')
        results['steps'].append({'command': command, 'exit_code': code, 'output': output, 'required_markers': list(markers)})
        return code == 0
    ok = run([sys.executable, generator, '--profile', profile, '--output-dir', generated])
    if ok:
        results['generated_package_sha256'] = hashlib.sha256(package.read_bytes()).hexdigest()
        ok = run([args.iverilog, '-g2012', '-s', 'tb_m6_joint_axis_stub', '-o', binary, package, rtl, tb])
    if ok: ok = run([args.vvp, binary], MARKERS)
    wrapper_binary = out/'wrapper.vvp'
    if ok:
        ok = run([args.iverilog, '-g2012', '-s', 'tb_navigator_m6_joint_probe', '-o', wrapper_binary, package, *control, rtl, wrapper, wrapper_tb])
    if ok:
        ok = run([args.vvp, wrapper_binary], ['PASS WRAPPER physical AXIL and tail IRQ', 'PASS WRAPPER reset feedback and clean registers', 'PASS WRAPPER ALL'])
    (out/'results.json').write_text(json.dumps(results, indent=2)+'\n', encoding='utf-8')
    return 0 if ok else 1

if __name__ == '__main__': sys.exit(main())



