"""Derive an offline M6 projection profile from the validated P1-006 schedule."""

import argparse
import hashlib
import json
from pathlib import Path

from generate_m6_control_profile import PROFILE
from validate_bundle import validate_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()

    manifest = validate_bundle(args.bundle)
    profile = json.loads(PROFILE.read_text(encoding='utf-8'))
    projection_ids = {'out': 1, 'ffn3': 2}  # ASR_STAGING_PROJECTION_* in the M5 UAPI
    if {block['name'] for block in manifest['blocks']} != set(projection_ids):
        raise ValueError('unexpected projection bundle')
    works = []
    for block in manifest['blocks']:
        name = block['name']
        schedule = json.loads((args.bundle / name / 'schedule.json').read_text(encoding='utf-8'))
        if schedule['axis_bytes'] != 8 or schedule['tile'] != {'m': 8, 'k': 64, 'n': 8}:
            raise ValueError('unsupported projection transport or tile')
        for work in schedule['works']:
            dimensions = {field: work[field] for field in ('m0', 'n0', 'm_valid', 'n_valid')}
            works.append(dict(name=f'{name.upper()}_{work["work_id"]}', block_id=projection_ids[name],
                              shape_id=1, work_id=work['work_id'], expect_in_bytes=work['input_bytes'],
                              expect_out_bytes=work['output_bytes'], k_total=schedule['gemm']['k'], **dimensions))
    profile.pop('vectors')
    profile.pop('verification')
    profile.update(profile_id='navigator-projection-control-offline-v1', task_id='P4-004',
                   status='offline', purpose='M6/M7/M8 control and data simulation', works=works,
                   projection_bundle_sha256=hashlib.sha256((args.bundle / 'manifest.json').read_bytes()).hexdigest())
    identities = dict(BUILD_ID=0xF6000004, CONFIG_ID=0xF6000304)
    profile['constants'].update(identities, MAX_IN_PACKET_BYTES=max(w['expect_in_bytes'] for w in works),
                                MAX_OUT_PACKET_BYTES=max(w['expect_out_bytes'] for w in works))
    for name, value in identities.items():
        profile['registers'][name]['reset'] = value
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(profile, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
