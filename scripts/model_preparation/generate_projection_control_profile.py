"""Derive an offline M6 projection profile from the validated P1-006 schedule."""

import argparse
import hashlib
import json
from pathlib import Path

from generate_m6_control_profile import PROFILE
from validate_bundle import validate_bundle


def third_schedule(candidate_dir, legacy_bundle, model_sha256):
    manifest_path = candidate_dir / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    candidate = manifest['candidate']
    relative = 'ffn3_next/schedule.json'
    schedule = (candidate_dir / relative).read_bytes()
    if (manifest.get('scope') != 'opt_in_third_candidate' or manifest.get('deployable') is not False
            or manifest['source_model']['sha256'] != model_sha256
            or candidate['node'] != '/feed_forward3/out_proj_1/MatMul_quant'
            or (candidate['block_id'], candidate['shape_id'], candidate['work_count']) != (3, 1, 96)
            or hashlib.sha256(schedule).hexdigest() != manifest['generated_files'][relative]['sha256']
            or schedule != (legacy_bundle / 'ffn3/schedule.json').read_bytes()):
        raise ValueError('invalid third projection identity or schedule')
    return json.loads(schedule), hashlib.sha256(manifest_path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--third-candidate', type=Path, help='add block 3 to an offline candidate ROM')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()

    manifest = validate_bundle(args.bundle)
    profile = json.loads(PROFILE.read_text(encoding='utf-8'))
    projection_ids = {'out': 1, 'ffn3': 2}  # ASR_STAGING_PROJECTION_* in the M5 UAPI
    if {block['name'] for block in manifest['blocks']} != set(projection_ids):
        raise ValueError('unexpected projection bundle')
    schedules = {}
    for block in manifest['blocks']:
        name = block['name']
        schedules[name] = json.loads((args.bundle / name / 'schedule.json').read_text(encoding='utf-8'))
    if args.third_candidate:
        schedules['ffn3_next'], candidate_sha = third_schedule(args.third_candidate, args.bundle, manifest['model']['sha256'])
        projection_ids['ffn3_next'] = 3
    works = []
    for name, schedule in schedules.items():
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
    if args.third_candidate:
        profile.update(profile_id='third-projection-offline-candidate-v1', deployable=False,
                       third_candidate_manifest_sha256=candidate_sha)
        identities.update(BUILD_ID=0xF6000007, CONFIG_ID=0xF6000307)
    profile['constants'].update(identities, MAX_IN_PACKET_BYTES=max(w['expect_in_bytes'] for w in works),
                                MAX_OUT_PACKET_BYTES=max(w['expect_out_bytes'] for w in works))
    for name, value in identities.items():
        profile['registers'][name]['reset'] = value
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(profile, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
