#!/usr/bin/env python3
"""Build the finite MIC waveform replay with a C++11 GCC-compatible toolchain."""

import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
AUDIO = ROOT / 'ps/app/audio'
UPSTREAM = ROOT / 'third_party/src/sherpa_resample_5572246'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cxx', default=os.environ.get('CXX', 'g++'))
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--flag', action='append', default=[], help='extra GCC-compatible driver argument')
    args = parser.parse_args()

    sources = [AUDIO / name for name in (
        'mic_finite_replay.cc', 'audio_frontend.cc', 'audio_epoch_coordinator.cc',
        'period_ingest.cc', 'pcm_normalizer.cc', 'stream_resampler.cc', 'wave_queue.cc',
    )]
    sources.append(UPSTREAM / 'sherpa-onnx/csrc/resample.cc')
    for source in sources:
        if not source.is_file():
            parser.error(f'missing source {source}')

    output_dir = args.output_dir.resolve()
    try:
        output_dir.mkdir(parents=True, exist_ok=False)
        binary = output_dir / ('mic_finite_replay.exe' if os.name == 'nt' else 'mic_finite_replay')
        command = [args.cxx, '-std=c++11', '-O2', '-Wall', '-Wextra', '-Werror', '-pthread',
                   *args.flag, '-I', str(ROOT / 'ps/include'), '-I', str(AUDIO), '-I', str(UPSTREAM),
                   *map(str, sources), '-o', str(binary)]
        print(shlex.join(command), flush=True)
        return subprocess.run(command, cwd=ROOT, check=False).returncode
    except OSError as error:
        print(f'mic_finite_replay build: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
