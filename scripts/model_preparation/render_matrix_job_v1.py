"""Render the fixed-node identity table for the offline v1 HAL from its M3 profile."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
profile = json.loads((root/'configs/model_preparation/matrix_job_v1_candidate.json').read_text())
nodes = profile['nodes']
if profile['deployable'] or [(n['node'], n['m'], n['k'], n['n']) for n in nodes] != [
        ('OUT', 32, 2432, 192), ('FFN3', 32, 640, 192)]:
    raise ValueError("unsupported v1 profile")
Path(sys.argv[1]).write_text(''.join(
    '{%d, "%s", "%s"},\n' % (n['k'], n['b_sha256'], n['panel_sha256']) for n in nodes))
