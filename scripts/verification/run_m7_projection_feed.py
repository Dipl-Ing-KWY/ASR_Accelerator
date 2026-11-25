#!/usr/bin/env python3
"""Reproduce the M7/M8 packed-input and independent arithmetic checks."""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / 'model/prepared/20261123-navigator-8x8-reference'
PROFILE = ROOT / 'configs/model_preparation/navigator_dma_8x8_reference.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_synthetic(k, rows, cols, za):
    """Build physical tiles independently; deliberately poison every invalid byte."""
    a = lambda r, q: (r * 41 + q * 17 + 23) % 256
    b = lambda q, c: ((q * 29 + c * 31 + 7) % 256) - 128
    packet = bytearray([za] + [0] * 7)
    for start in range(0, k, 64):
        for row in range(8):
            for q in range(64):
                packet.append(a(row, start + q) if row < rows and start + q < k
                              else (0x35 + row * 13 + q * 3) % 256)
        for q in range(64):
            for col in range(8):
                packet.append(b(start + q, col) & 255 if col < cols and start + q < k
                              else (0xa9 + q * 5 + col * 7) % 256)
    expected = [sum((a(r, q) - za) * b(q, c) for q in range(k))
                for r in range(rows) for c in range(cols)]
    assert all(-(1 << 31) <= v < (1 << 31) for v in expected)
    return packet, expected


def version(command):
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, check=False)
    return {'command': command, 'exit_code': result.returncode,
            'output': result.stdout.strip()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, required=True)
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument('--work-output', action='store_true', help='replay through the complete M7/M8 work output')
    stage.add_argument('--joint-control', action='store_true', help='include M6 AXI-Lite, work selection, and IRQ')
    stage.add_argument('--board-wrapper', action='store_true', help='exercise the physical AXI-Lite address and GPIO reset bridge')
    parser.add_argument('--overlap-load', action='store_true', help='select experimental dual-bank feeder in work-output replay')
    parser.add_argument('--steady-tx', action='store_true', help='hold the success-path output sink ready in work-output replay')
    args = parser.parse_args()
    if (args.overlap_load or args.steady_tx) and not args.work_output:
        parser.error('--overlap-load and --steady-tx require --work-output')
    joint_control = args.joint_control or args.board_wrapper
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    packets, golden, inputs = [], [], [BUNDLE / 'manifest.json', PROFILE]
    for name in ('out', 'ffn3'):
        schedule_path = BUNDLE / name / 'schedule.json'
        packet_path = BUNDLE / name / 'input_packets.bin'
        result_path = BUNDLE / name / 'output_packets.bin'
        inputs.extend([schedule_path, packet_path, result_path])
        schedule = json.loads(schedule_path.read_text())
        work = schedule['works'][0]
        expected_k, expected_bytes = {'out': (2432, 38920), 'ffn3': (640, 10248)}[name]
        if (schedule['gemm']['k'] != expected_k or
                schedule['tile'] != {'m': 8, 'k': 64, 'n': 8} or
                any(work[field] != value for field, value in {
                    'work_id': 0, 'batch_instance': 0, 'm0': 0, 'n0': 0,
                    'm_valid': 8, 'n_valid': 8, 'tx_slot_offset': 0,
                    'input_bytes': expected_bytes, 'output_bytes': 256,
                    'slice_count': expected_k // 64}.items())):
            raise ValueError(f'{name} schedule does not match fixed testbench fixture')
        blob = packet_path.read_bytes()
        packets.append(blob[work['tx_slot_offset']:work['tx_slot_offset'] + work['input_bytes']])
        results = result_path.read_bytes()[:work['output_bytes']]
        if len(packets[-1]) != expected_bytes or len(results) != 256:
            raise ValueError(f'{name} packet or golden is truncated')
        golden.extend(int.from_bytes(results[i:i + 4], 'little', signed=True)
                      for i in range(0, len(results), 4))

    # Lower-right work of an independently generated 9 x 65 x 10 matrix.
    za = 193
    a = lambda r, q: (r * 41 + q * 17 + 23) % 256
    b = lambda q, c: ((q * 29 + c * 31 + 7) % 256) - 128
    packet = bytearray([za] + [0] * 7)
    for start in (0, 64):
        for r in range(8):
            for q in range(64):
                packet.append(a(8, start + q) if r == 0 and start + q < 65 else za)
        for q in range(64):
            for c in range(8):
                packet.append(b(start + q, 8 + c) & 255 if c < 2 and start + q < 65 else 0)
    packets.append(packet)
    golden.extend(sum((a(8, q) - za) * b(q, 8 + c) for q in range(65)) for c in range(2))

    for k, rows, cols, za in [(1, 3, 5, 17), (63, 7, 1, 226),
                              (64, 2, 8, 67), (4096, 8, 7, 129)]:
        packet, result = make_synthetic(k, rows, cols, za)
        packets.append(packet)
        golden.extend(result)
    packet_file, gold_file = output / 'packet.hex', output / 'gold.hex'
    packet_file.write_text(''.join(f'{x:02x}\n' for packet in packets for x in packet))
    gold_file.write_text(''.join(f'{x & 0xffffffff:08x}\n' for x in golden))
    top = 'tb_m7_projection_work' if args.work_output else 'tb_m7_projection_feed'
    tb = ROOT / f'pl/tb/dataflow/{top}.sv'
    commands = []
    generated_control = []
    if joint_control:
        top = 'tb_navigator_projection_core'
        tb = ROOT / f'pl/tb/integration/{top}.sv'
        preparation = ROOT / 'scripts/model_preparation'
        derive = preparation / 'generate_projection_control_profile.py'
        emit = preparation / 'generate_m6_control_profile.py'
        profile, generated = output / 'control_profile.json', output / 'generated'
        commands += [[sys.executable, str(derive), '--bundle', str(BUNDLE), '--output', str(profile)],
                     [sys.executable, str(emit), '--profile', str(profile), '--output-dir', str(generated)]]
        inputs += [derive, emit, preparation / 'validate_bundle.py',
                   ROOT / 'configs/verification/m6_control_synthetic.json',
                   ROOT / 'docs/spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md',
                   ROOT / 'docs/spec/implementation/M6_P4_004_PROJECTION_CORE.md']
        generated_control = [profile, generated / 'm6_control_params_pkg.sv',
                             generated / 'asr_m6_control_generated.h']
    sources = [BUNDLE / 'reference_constants.sv', tb,
               ROOT / 'pl/rtl/dataflow/m7_projection_feed.sv', ROOT / 'pl/rtl/dataflow/tile_ram.sv',
               ROOT / 'pl/rtl/dataflow/operand_reader.sv', ROOT / 'pl/rtl/compute/compute_engine_top.sv',
               ROOT / 'pl/rtl/compute/systolic_array.sv']
    if args.work_output or joint_control:
        sources += [ROOT / 'pl/rtl/dataflow' / f'{name}.sv' for name in
                    ('result_store', 'axis_tx_packer', 'm7_projection_work')]
        inputs += [ROOT / 'docs/spec/implementation' / name for name in
                   ('M7_8X8_RESULT_TX.md', '07_DATAFLOW_BUFFER_IMPL.md')]
    if args.overlap_load:
        sources += [ROOT / 'pl/rtl/dataflow/m7_projection_feed_overlap.sv']
        inputs += [ROOT / 'docs/spec/implementation/M7_8X8_OVERLAP_CANDIDATE.md']
    if joint_control:
        sources += [ROOT / 'pl/rtl/control' / f'{name}.sv' for name in
                    ('axil_frontend', 'register_file', 'control_counters', 'work_validator',
                     'work_sequencer', 'event_irq', 'accelerator_control_top')]
        sources += [ROOT / 'pl/rtl/integration/navigator_projection_core.sv']
    if args.board_wrapper:
        sources += [ROOT / 'pl/rtl/integration/navigator_m6_joint_probe.v']
    inputs.extend(sources + [Path(__file__).resolve()])
    if joint_control:
        sources.insert(0, generated_control[1])
    compile_cmd = ['iverilog', '-g2012', '-s', top, '-o',
                   str(output / 'simulation.vvp'), *map(str, sources)]
    if args.board_wrapper:
        compile_cmd.insert(2, '-DTEST_NAVIGATOR_BOARD_BRIDGE')
    if args.overlap_load:
        compile_cmd.insert(2, '-Ptb_m7_projection_work.OVERLAP_LOAD=1')
    sim_cmd = ['vvp', str(output / 'simulation.vvp'), '+packet=' + str(packet_file),
               '+gold=' + str(gold_file)]
    if args.steady_tx:
        sim_cmd.append('+steady_tx')
    runs = []
    commands += [compile_cmd, sim_cmd]
    for command in commands:
        result = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, check=False)
        runs.append({'command': command, 'exit_code': result.returncode, 'output': result.stdout})
        if result.returncode:
            break
    log = output / 'simulation.log'
    log.write_text('\n'.join(run['output'] for run in runs))
    marker = 'PASS M7 projection work' if args.work_output else 'PASS M7 projection feed'
    if joint_control:
        marker = 'PASS Navigator projection core'
    passed = (len(runs) == len(commands) and all(run['exit_code'] == 0 for run in runs)
              and marker in runs[-1]['output'])
    generated = [packet_file, gold_file, log, *[p for p in generated_control if p.is_file()]]
    if (output / 'simulation.vvp').exists():
        generated.append(output / 'simulation.vvp')
    manifest = {'status': 'PASS' if passed else 'FAIL', 'platform': platform.platform(),
                'python': sys.version, 'tools': {'iverilog': version(['iverilog', '-V']),
                                                 'vvp': version(['vvp', '-V'])},
                'inputs': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
                'outputs': {p.relative_to(output).as_posix(): sha(p) for p in generated}, 'runs': runs,
                'coverage': {'test_ids': ['T-DATA-01', 'T-DATA-02', 'T-DATA-03'],
                             'units': ['M7.S02', 'M7.S03', 'M7.S04'],
                             'requirements': ['M07-FR-001', 'M07-FR-002', 'M07-FR-003',
                                              'M07-TM-001', 'M07-TM-002', 'M07-TM-003',
                                              'M07-TM-004', 'M07-ERR-001'],
                             'seed': 'deterministic arithmetic patterns, no random seed'},
                'limitations': ['Representative real works only; response stub exercises K=1 only',
                                'Internal read-credit occupancy is not directly measured',
                                'Reset in all load/feed subphases and exhaustive protocol combinations not covered',
                                'No DMA, board or physical implementation validation']}
    if args.work_output:
        manifest['coverage'] = {'test_ids': ['T-DATA-01', 'T-DATA-02', 'T-DATA-03'],
                                'units': ['M7.S01', 'M7.S02', 'M7.S03', 'M7.S04', 'M7.S05',
                                          'M7.S06', 'M7.S07', 'M8'],
                                'scenario': 'two real works, five independent synthetic shapes, '
                                            'malformed packet, stalled cancel, reset and replay'}
        manifest['limitations'] = ['Representative real works only',
                                   'No M6, DMA, board or physical implementation validation']
    if joint_control:
        manifest['coverage'] = {'test_ids': ['T-CTRL-01', 'T-CTRL-02', 'T-CTRL-03', 'T-DATA-01',
                                            'T-DATA-02', 'T-COMPUTE-01', 'T-INTEG-01'],
                                'units': ['M6', 'M7', 'M8'],
                                'scenario': 'real out and ffn3, AXI-Lite setup and completion IRQ, '
                                            'abort with stalled beat, reset, malformed packet and selection'}
        manifest['limitations'] = ['Representative real works only',
                                   'No PS/BD, DMA, board or physical implementation validation']
        if args.board_wrapper:
            manifest['coverage']['scenario'] += ', full AXI address relocation and GPIO local reset'
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    print(runs[-1]['output'])
    raise SystemExit(0 if passed else 1)


if __name__ == '__main__':
    main()
