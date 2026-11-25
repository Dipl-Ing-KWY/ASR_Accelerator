"""Build the host-only ORT 1.24.4 CPU reference DLL with llvm-mingw."""
import argparse
import hashlib
import sys
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
SDK = ROOT / 'build/host/p1_win_final/sdk/onnxruntime-win-x64-MD-Release-1.24.4'
CXX = ROOT / 'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe'
sys.path.insert(0, str(ROOT / 'scripts/model_preparation'))
from fixed_projection_config import CONFIG, load_projection_config

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=pathlib.Path, required=True)
    parser.add_argument('--cxx', type=pathlib.Path, default=CXX)
    parser.add_argument('--sdk', type=pathlib.Path, default=SDK)
    args = parser.parse_args()
    config = load_projection_config()
    config_bytes = CONFIG.read_bytes()
    blocks = config['blocks']
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = args.output_dir / 'reference_kernel.dll'
    if output.exists():
        raise SystemExit(f'refusing to overwrite {output}')
    header = args.output_dir / 'fixed_projection_shapes.h'
    if header.exists():
        raise SystemExit(f'refusing to overwrite {header}')
    config_sha = hashlib.sha256(config_bytes).hexdigest()
    rows = ',\n'.join('  {{%s}, {%s}, {%s}}' % tuple(
        ', '.join(map(str, block[key])) for key in ('a_shape', 'b_shape', 'y_shape')) for block in blocks)
    header.write_text('// Generated from configs/model_preparation/fixed_projection_reference.json\n'
                      '// SHA-256: ' + config_sha + '\n'
                      'struct ProjectionShape { int64_t a[3]; int64_t b[2]; int64_t y[3]; };\n'
                      'constexpr ProjectionShape kProjectionShapes[] = {\n' + rows + '\n};\n', encoding='utf-8')
    cmd = [str(args.cxx), '-std=c++17', '-O2', '-shared', '-static',
           '-I', str(args.sdk / 'include'), '-I', str(args.output_dir.resolve()), str(ROOT / 'ps/ort_custom_op/reference_kernel.cc'),
           '-o', str(output)]
    print(subprocess.list2cmdline(cmd), flush=True)
    subprocess.run(cmd, check=True)
    print(output.resolve())

if __name__ == '__main__':
    main()
