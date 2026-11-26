#!/usr/bin/env python3
"""Verify and bind the offline Navigator P4-005 replay artifacts."""

import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
BOARD_TESTS = ROOT / 'tests/dma/board'
BIT_NAME = 'navigator_projection_system.bit'
XSA_NAME = 'navigator_projection_system.xsa'
MODULE_NAME = 'asr_projection_replay.ko'
FPGA_NAME = 'asr-p4005-projection.bin'
VECTOR_NAME = 'p4_005_projection_replay_v1.bin'
DTBO_NAME = 'navigator-projection-replay.dtbo'
VERMAGIC = b'6.12.40-xilinx-g31626ef92ff1 SMP preempt mod_unload modversions ARMv7 p2v8'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bit_payload(data, user_id=None):
    pos = 2 + int.from_bytes(data[:2], 'big')
    if data[pos:pos + 2] != b'\x00\x01':
        raise ValueError('invalid Vivado bitstream header')
    pos += 2
    for field in b'abcd':
        if data[pos] != field:
            raise ValueError('invalid Vivado bitstream field')
        end = pos + 3 + int.from_bytes(data[pos + 1:pos + 3], 'big')
        if field == ord('a') and user_id is not None:
            fields = data[pos + 3:end].rstrip(b'\0').lower().split(b';')
            actual = [value.removeprefix(b'userid=').removeprefix(b'0x')
                      for value in fields if value.startswith(b'userid=')]
            if actual != [user_id.removeprefix('0x').encode('ascii')]:
                raise ValueError('Vivado bitstream USERID does not match the candidate fixture')
        pos = end
    size = int.from_bytes(data[pos + 1:pos + 5], 'big')
    if data[pos:pos + 1] != b'e' or size != len(data) - pos - 5 or size % 4:
        raise ValueError('invalid Vivado packet payload')
    return data[pos + 5:]


def canonical_vectors(bundle, array_side=8):
    data = bytearray()
    is_candidate = array_side == 16
    work_sizes = (('p1', 77832), ('p2', 20488)) if is_candidate else (('out', 38920), ('ffn3', 10248))
    rx_bytes = 1024 if is_candidate else 256
    for name, expected in work_sizes:
        folder = bundle / name
        schedule = json.loads((folder / 'schedule.json').read_text(encoding='utf-8'))
        work = schedule['works'][0]
        if (work['work_id'], work['input_bytes'], work['output_bytes']) != (0, expected, rx_bytes):
            raise ValueError(f'{name} does not match the replay work')
        start = work['tx_slot_offset']
        packet = (folder / 'input_packets.bin').read_bytes()[start:start + expected]
        golden = (folder / 'output_packets.bin').read_bytes()[:rx_bytes]
        if len(packet) != expected or len(golden) != rx_bytes:
            raise ValueError(f'{name} packet or Golden is incomplete')
        data.extend(packet)
        data.extend(golden)
    return data


def check_handoff(data, btt_bits=16):
    hw = ElementTree.fromstring(data)
    device = hw.find('SYSTEMINFO').attrib
    if tuple(device[field] for field in ('DEVICE', 'PACKAGE', 'SPEEDGRADE')) != ('7z020', 'clg400', '-2'):
        raise ValueError('unexpected Navigator part in XSA')
    modules = {module.get('INSTANCE'): module for module in hw.findall('.//MODULE')}
    ps, dma, irq = (modules[name] for name in ('ps7', 'accel_dma', 'accel_irq'))
    addresses = {(x.get('INSTANCE'), x.get('BASEVALUE'), x.get('HIGHVALUE'))
                 for x in ps.findall('.//MEMRANGE') if x.get('MASTERBUSINTERFACE') == 'M_AXI_GP0'}
    if not {('accel_dma', '0x40400000', '0x4040FFFF'), ('M6_AXI', '0x43C00000', '0x43C0FFFF'),
            ('m6_gpio', '0x43C10000', '0x43C1FFFF')} <= addresses:
        raise ValueError('unexpected GP0 register windows in XSA')
    memory = {(x.get('MASTERBUSINTERFACE'), x.get('SLAVEBUSINTERFACE'), x.get('BASEVALUE'), x.get('HIGHVALUE'))
              for x in dma.findall('.//MEMRANGE')}
    if not {(f'M_AXI_{direction}', 'S_AXI_HP0', '0x00000000', '0x3FFFFFFF')
            for direction in ('MM2S', 'S2MM')} <= memory:
        raise ValueError('unexpected AXI DMA HP0 paths or DDR span')
    dma_params = {parameter.get('NAME'): parameter.get('VALUE') for parameter in dma.findall('.//PARAMETER')}
    expected = {'C_INCLUDE_SG': '0', 'C_MICRO_DMA': '0', 'C_SG_LENGTH_WIDTH': str(btt_bits),
                'C_INCLUDE_MM2S_DRE': '0', 'C_INCLUDE_S2MM_DRE': '0',
                'C_M_AXIS_MM2S_TDATA_WIDTH': '64', 'C_S_AXIS_S2MM_TDATA_WIDTH': '64'}
    if any(dma_params.get(key) != value for key, value in expected.items()):
        raise ValueError('unexpected AXI DMA parameters in XSA')
    ports = {port.get('NAME'): port for port in hw.findall('./EXTERNALPORTS/PORT')}
    if (ports['joint_clk'].get('CLKFREQUENCY') != '100000000' or
            ports['joint_rst'].get('POLARITY') != 'ACTIVE_HIGH' or
            ports['joint_clk'].get('SIGNAME') != 'ps7_FCLK_CLK0'):
        raise ValueError('unexpected FCLK0 or reset in XSA')
    irq_pins = {port.get('NAME'): port.get('SIGNAME') for port in irq.findall('./PORTS/PORT')}
    if [irq_pins.get(f'In{index}') for index in range(3)] != [
            'accel_dma_mm2s_introut', 'accel_dma_s2mm_introut', ports['joint_irq'].get('SIGNAME')]:
        raise ValueError('unexpected DMA or M6 IRQ wiring in XSA')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('hardware-dir', 'module', 'fpga-firmware', 'vectors', 'overlay', 'bundle',
                   'vector-validation', 'output-dir'):
        parser.add_argument(f'--{option}', type=Path, required=True)
    parser.add_argument('--array-side', type=int, choices=(8, 16), default=8)
    parser.add_argument('--dtc', default='dtc', help='device-tree compiler for the 16x16 overlay check')
    args = parser.parse_args()
    candidate = args.array_side == 16
    btt_bits = 17 if candidate else 16
    fixture_id = '0xf6001000' if candidate else '0xf6000500'
    fpga_name = 'asr-navigator-16x16-projection.bin' if candidate else FPGA_NAME
    vector_name = 'navigator_16x16_projection_replay_v1.bin' if candidate else VECTOR_NAME
    hw = args.hardware_dir
    bit_path, xsa_path = hw / BIT_NAME, hw / XSA_NAME
    timing = (hw / 'implemented_timing.rpt').read_text(encoding='utf-8')
    if 'All user specified timing constraints are met.' not in timing:
        raise ValueError('system timing has not passed')
    bit = bit_path.read_bytes()
    with ZipFile(xsa_path) as xsa:
        members = [name for name in xsa.namelist() if name.endswith('.bit')]
        handoff = [name for name in xsa.namelist() if name.endswith('.hwh')]
        if len(members) > 1 or (members and xsa.read(members[0]) != bit) or xsa.testzip():
            raise ValueError('XSA integrity or embedded bitstream mismatch')
        if len(handoff) != 1:
            raise ValueError('XSA must contain the navigator_ps hardware handoff')
        hw_metadata = xsa.read(handoff[0])
        check_handoff(hw_metadata, btt_bits)
    fpga = args.fpga_firmware.read_bytes()
    payload = bit_payload(bit, fixture_id if candidate else None)
    swapped = b''.join(payload[i:i + 4][::-1] for i in range(0, len(payload), 4))
    padding = fpga[len(swapped):]
    if not fpga.startswith(swapped) or padding not in (b'', b'\x00\x00\x00\x20'):
        raise ValueError('Linux FPGA firmware does not match the Vivado bitstream')
    module = args.module.read_bytes()
    if (module[:6] != b'\x7fELF\x01\x01' or struct.unpack_from('<HH', module, 16) != (1, 40)
            or b'vermagic=' + VERMAGIC not in module or b'name=asr_projection_replay\0' not in module):
        raise ValueError('kernel module ARM32 ABI, name, or vermagic mismatch')
    vectors = args.vectors.read_bytes()
    if vectors != canonical_vectors(args.bundle, args.array_side):
        raise ValueError('projection vector bytes do not match the source bundle')
    source_manifest = sha((args.bundle / 'manifest.json').read_bytes())
    validation = args.vector_validation.read_bytes()
    validation_record = json.loads(validation)
    if validation_record.get('status') != 'PASS' or validation_record.get('manifest_sha256') != source_manifest:
        raise ValueError('independent vector validation does not match the source bundle')
    if any(value.encode('ascii') not in module for value in (sha(vectors), sha(validation), source_manifest)):
        raise ValueError('ARM32 module is not bound to these vectors and validation')
    overlay = args.overlay.read_bytes()
    if not overlay.startswith(b'\xd0\x0d\xfe\xed') or b'asr,navigator-projection-replay-v1\0' not in overlay:
        raise ValueError('projection device-tree overlay identity mismatch')
    if candidate:
        dts = subprocess.check_output([args.dtc, '-I', 'dtb', '-O', 'dts', str(args.overlay)], text=True)
        provider = re.search(r'dma@40400000\s*\{([^{}]+)', dts)
        if not provider or not re.search(r'xlnx,sg-length-width\s*=\s*<0x0*11>;', provider[1]):
            raise ValueError('overlay does not describe the 17-bit DMA at 0x40400000')

    files = {
        BIT_NAME: bit_path, XSA_NAME: xsa_path, MODULE_NAME: args.module, DTBO_NAME: args.overlay,
        f'firmware/asr/{fpga_name}': args.fpga_firmware, f'firmware/asr/{vector_name}': args.vectors,
        'vector_validation.json': args.vector_validation,
        'run_p4_005_projection_replay.sh': BOARD_TESTS / 'run_p4_005_projection_replay.sh',
        'check_p4_005_projection_replay.awk': BOARD_TESTS / 'check_p4_005_projection_replay.awk',
    }
    checksums = {name: sha(source.read_bytes()) for name, source in files.items()}
    manifest = {
        'status': 'OFFLINE_CANDIDATE', 'deployable': False, 'board_test': 'NOT_RUN',
        'fixture_id': fixture_id, 'kernel_vermagic': VERMAGIC.decode('ascii'),
        'xsa_hardware_handoff_sha256': sha(hw_metadata), 'xsa_contains_bitstream': bool(members),
        'source_manifest_sha256': source_manifest,
        'validation_sha256': checksums['vector_validation.json'], 'files': checksums,
    }
    if candidate:
        manifest.update(array_side=args.array_side, dma_btt_bits=btt_bits)
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=False)
    for name, source in files.items():
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    identity = output / 'manifest.json'
    identity.write_text(json.dumps(manifest, indent=2) + '\n', encoding='ascii', newline='\n')
    checksums['manifest.json'] = sha(identity.read_bytes())
    environment = output / 'replay.env'
    environment.write_text(
        (f'export ASR_PROJECTION_REPLAY_ARRAY_SIDE={args.array_side}\n' if candidate else '') +
        f'FPGA_SHA256={checksums[f"firmware/asr/{fpga_name}"]}\n'
        f'VECTORS_SHA256={checksums[f"firmware/asr/{vector_name}"]}\n'
        f'SOURCE_MANIFEST_SHA256={manifest["source_manifest_sha256"]}\n'
        f'VALIDATION_SHA256={manifest["validation_sha256"]}\n',
        encoding='ascii', newline='\n')
    checksums['replay.env'] = sha(environment.read_bytes())
    (output / 'SHA256SUMS').write_text(''.join(f'{value}  {file}\n' for file, value in checksums.items()),
                                     encoding='ascii', newline='\n')
    print(f'PASS offline projection replay package {output}')


if __name__ == '__main__':
    main()
