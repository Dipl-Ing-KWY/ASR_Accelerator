"""Load the approved host reference projection configuration."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / 'configs/model_preparation/fixed_projection_reference.json'
APPROVED_NODES = frozenset(('/out/MatMul_quant', '/feed_forward3/out_proj/MatMul_quant'))


def load_projection_config():
    config = json.loads(CONFIG.read_text(encoding='utf-8-sig'))
    blocks = config.get('blocks')
    if config.get('schema_version') != 1 or not isinstance(blocks, list) or len(blocks) != len(APPROVED_NODES):
        raise ValueError('invalid projection configuration schema')
    seen = set()
    for block in blocks:
        if not isinstance(block, dict) or set(block) != {'node', 'a_shape', 'b_shape', 'y_shape'}:
            raise ValueError('invalid projection configuration block')
        name = block['node']
        if name not in APPROVED_NODES or name in seen:
            raise ValueError('unsupported or duplicate projection node')
        seen.add(name)
        a, b, y = (block[key] for key in ('a_shape', 'b_shape', 'y_shape'))
        if (not all(isinstance(shape, list) and len(shape) == rank and
                    all(type(dim) is int and dim > 0 for dim in shape)
                    for shape, rank in ((a, 3), (b, 2), (y, 3))) or
            a[:2] != y[:2] or a[2] != b[0] or b[1] != y[2]):
            raise ValueError('invalid or inconsistent projection shapes')
    return config
