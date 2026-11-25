#!/usr/bin/env python3
"""Validate paired P1-004 CPU JSONL and summarize exploratory measurements."""
import argparse
import hashlib
import json
import math
import statistics
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def integer(obj, key, minimum):
    v = obj.get(key)
    if type(v) is not int or v < minimum:
        raise ValueError(f'{key} must be an integer >= {minimum}')
    return v


def ident(obj):
    value = obj.get('id')
    if not isinstance(value, str) or not value:
        raise ValueError('id must be a nonempty string')
    return value


def distribution(values):
    vals = sorted(values)
    def q(p):
        pos = (len(vals) - 1) * p
        lo = int(pos)
        hi = min(lo + 1, len(vals) - 1)
        return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)
    return {'n': len(vals), 'mean': statistics.fmean(vals), 'max': vals[-1],
            'p50': q(.5), 'p95': q(.95), 'p99': q(.99),
            'quantile_method': 'linear interpolation at (n-1)*p',
            'tail_note': 'exploratory; tail quantiles may be unstable'}


def read_run(path, expected):
    meta = []
    utterances = []
    chunks = defaultdict(list)
    with open(path, encoding='utf-8') as f:
        for line_no, line in enumerate(f, 1):
            try:
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    raise ValueError('record must be an object')
                typ = obj.get('type')
                if typ == 'meta':
                    meta.append(obj)
                elif typ in ('utterance', 'chunk'):
                    key = (integer(obj, 'repeat', 1), ident(obj))
                    if typ == 'utterance':
                        integer(obj, 'samples', 1)
                        integer(obj, 'service_ns', 1)
                        integer(obj, 'decode_calls', 1)
                        if not isinstance(obj.get('transcript'), str):
                            raise ValueError('transcript must be a string')
                        utterances.append(obj)
                    else:
                        integer(obj, 'ordinal', 1)
                        begin = integer(obj, 'begin_ns', 1)
                        end = integer(obj, 'end_ns', 1)
                        if end <= begin or obj.get('phase') not in ('input', 'flush'):
                            raise ValueError('invalid chunk interval or phase')
                        chunks[key].append(obj)
                else:
                    raise ValueError('unknown record type')
            except (ValueError, TypeError) as e:
                raise ValueError(f'{path}:{line_no}: {e}') from e
    if len(meta) != 1:
        raise ValueError(f'{path}: expected exactly one meta')
    m = meta[0]
    for field, value in [('intra_op', expected), ('inter_op', 1), ('sample_rate_hz', 16000)]:
        if type(m.get(field)) is not int or m[field] != value:
            raise ValueError(f'{path}: {field} must be {value}')
    repeats = integer(m, 'repeats', 1)
    integer(m, 'warmups', 0)
    for field in ('init_ns', 'peak_rss_kib', 'os_threads'):
        integer(m, field, 1)
    if not utterances:
        raise ValueError(f'{path}: no measured utterances')
    keys = [(u['repeat'], u['id']) for u in utterances]
    if len(set(keys)) != len(keys) or set(keys) != set(chunks):
        raise ValueError(f'{path}: duplicate utterances or unmatched chunks')
    order = [u['id'] for u in utterances if u['repeat'] == 1]
    if not order:
        raise ValueError(f'{path}: missing repeat 1')
    wanted = [(repeat, id_) for repeat in range(1, repeats + 1) for id_ in order]
    if keys != wanted:
        raise ValueError(f'{path}: repeat or utterance order inconsistent')
    first_samples = {u['id']: u['samples'] for u in utterances if u['repeat'] == 1}
    durations = []
    for u in utterances:
        key = (u['repeat'], u['id'])
        cs = chunks[key]
        if u['samples'] != first_samples[u['id']] or len(cs) != u['decode_calls']:
            raise ValueError(f'{path}: {key} sample or decode count mismatch')
        if [c['ordinal'] for c in cs] != list(range(1, len(cs) + 1)):
            raise ValueError(f'{path}: {key} invalid chunk order')
        if any(a['end_ns'] > b['begin_ns'] for a, b in zip(cs, cs[1:])):
            raise ValueError(f'{path}: {key} overlapping/out-of-order chunks')
        phases = [c['phase'] for c in cs]
        if phases != sorted(phases, key=lambda p: p == 'flush'):
            raise ValueError(f'{path}: {key} input follows flush')
        if u['service_ns'] < cs[-1]['end_ns'] - cs[0]['begin_ns']:
            raise ValueError(f'{path}: {key} service shorter than decode span')
        durations.extend(c['end_ns'] - c['begin_ns'] for c in cs)
    total_ns = sum(u['service_ns'] for u in utterances)
    total_samples = sum(u['samples'] for u in utterances)
    summary = {'input_sha256': sha(path), 'meta': m, 'utterance_count': len(utterances),
               'samples': total_samples, 'service_ns': total_ns,
               'rtf_offline': total_ns * 16000 / (total_samples * 1e9),
               'utterance_rtf': distribution([u['service_ns'] * 16000 / (u['samples'] * 1e9) for u in utterances]),
               'decode_interval_ns': distribution(durations)}
    return utterances, summary


def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKC', s).casefold()
                   if not c.isspace() and not unicodedata.category(c).startswith('P'))


def edit_counts(a, b):
    # Deterministic minimum-edit alignment, tie order substitution, deletion, insertion.
    prev = [(j, 0, 0, j) for j in range(len(b) + 1)]
    for i, x in enumerate(a, 1):
        row = [(i, 0, i, 0)]
        for j, y in enumerate(b, 1):
            p = prev[j - 1]
            sub = (p[0] + (x != y), p[1] + (x != y), p[2], p[3])
            p = prev[j]
            delete = (p[0] + 1, p[1], p[2] + 1, p[3])
            p = row[-1]
            insert = (p[0] + 1, p[1], p[2], p[3] + 1)
            row.append(min((sub, delete, insert), key=lambda x: x[0]))
        prev = row
    return prev[-1]


def reference_check(utterances, path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    refs = {}
    for name, obj in data['demo'].items():
        if obj['sample_rate'] == 16000:
            refs[name] = (obj['samples'], obj['text'], None)
    for obj in data['fleurs']['examples']:
        item = (round(obj['audio_seconds'] * 16000), obj['text'], obj['reference'])
        for name in (obj['name'], obj['utterance_id']):
            if name in refs:
                raise ValueError(f'duplicate PC reference id {name}')
            refs[name] = item
    result = {'reference_sha256': sha(path), 'matched': 0, 'unmatched': [], 'text_mismatches': [],
              'empty_references': 0, 'reference_chars': 0, 'substitutions': 0, 'deletions': 0, 'insertions': 0}
    for u in utterances:
        ref = refs.get(u['id'])
        if ref is None or ref[0] != u['samples']:
            result['unmatched'].append({'repeat': u['repeat'], 'id': u['id'], 'reason': 'unknown ID' if ref is None else 'sample count mismatch'})
            continue
        result['matched'] += 1
        if u['transcript'] != ref[1]:
            result['text_mismatches'].append({'repeat': u['repeat'], 'id': u['id'], 'pc': ref[1], 'actual': u['transcript']})
        if ref[2] is not None:
            a, b = norm(ref[2]), norm(u['transcript'])
            if not a:
                result['empty_references'] += 1
                continue
            _, s, d, i = edit_counts(a, b)
            result['reference_chars'] += len(a)
            result['substitutions'] += s
            result['deletions'] += d
            result['insertions'] += i
    n = result['reference_chars']
    result['cer'] = (result['substitutions'] + result['deletions'] + result['insertions']) / n if n else None
    result['cer_normalization'] = 'NFKC, casefold, remove Unicode whitespace and punctuation'
    return result


def profile(path):
    events = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(events, list):
        raise ValueError('ORT profile must be a JSON array')
    groups = defaultdict(lambda: {'calls': 0, 'duration_us': 0})
    nodes = defaultdict(lambda: {'calls': 0, 'duration_us': 0})
    for ev in events:
        if not isinstance(ev, dict) or ev.get('cat') != 'Node' or not str(ev.get('name', '')).endswith('_kernel_time'):
            continue
        args = ev.get('args', {})
        dur = ev.get('dur')
        if not isinstance(args, dict) or not isinstance(args.get('op_name'), str) or isinstance(dur, bool) or not isinstance(dur, (int, float)) or not math.isfinite(dur) or dur < 0:
            raise ValueError('malformed ORT Node kernel_time event')
        group = groups[args['op_name']]
        group['calls'] += 1
        group['duration_us'] += dur
        node_name = ev['name'][:-len('_kernel_time')]
        node_index = args.get('node_index')
        if node_index is not None and (isinstance(node_index, bool) or not isinstance(node_index, (str, int))):
            raise ValueError('invalid ORT node_index')
        key = (node_name, str(node_index) if node_index is not None else None, args['op_name'])
        node = nodes[key]
        node['calls'] += 1
        node['duration_us'] += dur
    if not groups:
        raise ValueError('ORT profile has no Node kernel_time events')
    return {'input_sha256': sha(path), 'calls': sum(x['calls'] for x in groups.values()),
            'duration_us': sum(x['duration_us'] for x in groups.values()),
            'operators': dict(sorted(groups.items())),
            'nodes': [{'name': name, 'node_index': index, 'op_name': op,
                       'calls': values['calls'], 'duration_us': values['duration_us'],
                       'mean_duration_us': values['duration_us'] / values['calls']}
                      for (name, index, op), values in sorted(nodes.items(), key=lambda item: (item[0][0], item[0][1] or '', item[0][2]))],
            'note': 'sum of profiler event durations; overlapping events do not imply wall time'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--intra1', required=True)
    p.add_argument('--intra2', required=True)
    p.add_argument('--pc-baseline')
    p.add_argument('--ort-profile')
    p.add_argument('--output', help='write JSON to a new file; default stdout')
    args = p.parse_args()
    try:
        runs = [read_run(args.intra1, 1), read_run(args.intra2, 2)]
        us1, us2 = runs[0][0], runs[1][0]
        if [(u['repeat'], u['id'], u['samples']) for u in us1] != [(u['repeat'], u['id'], u['samples']) for u in us2]:
            raise ValueError('1/2 thread runs have different repeat, ID, order, or sample counts')
        if any(a['decode_calls'] != b['decode_calls'] for a, b in zip(us1, us2)):
            raise ValueError('1/2 thread runs have different paired decode counts')
        out = {'status': 'validated_exploratory', 'runs': {'1': runs[0][1], '2': runs[1][1]},
               'paired_transcript_mismatches': [{'repeat': a['repeat'], 'id': a['id'], 'intra1': a['transcript'], 'intra2': b['transcript']} for a, b in zip(us1, us2) if a['transcript'] != b['transcript']],
               'limitations': ['JSONL cannot establish input/model hash, audio format, runtime configuration, stream ownership, or service boundary; retain independent evidence.', 'No performance or CER acceptance threshold is applied.']}
        if args.pc_baseline:
            out['pc_comparison'] = {str(i + 1): reference_check(run[0], args.pc_baseline) for i, run in enumerate(runs)}
        if args.ort_profile:
            out['ort_profile'] = profile(args.ort_profile)
        rendered = json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        if args.output:
            with open(args.output, 'x', encoding='utf-8') as f:
                f.write(rendered)
        else:
            sys.stdout.write(rendered)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())


