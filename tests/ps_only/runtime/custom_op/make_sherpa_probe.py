#!/usr/bin/env python3
"""Create non-deployable sherpa smoke copy; never write the original model."""
import argparse
import hashlib
from pathlib import Path
import onnx
from onnx import TensorProto, helper

p = argparse.ArgumentParser()
p.add_argument('source', type=Path)
p.add_argument('output', type=Path)
a = p.parse_args()
if a.source.resolve() == a.output.resolve() or a.output.exists():
    raise SystemExit('output must be a new path distinct from the original')
m = onnx.load(a.source)
if not m.graph.input or m.graph.input[0].name != 'x' or m.graph.input[0].type.tensor_type.elem_type != TensorProto.FLOAT:
    raise SystemExit('unexpected model feature input')
if any(i.domain == 'asr.poc' for i in m.opset_import):
    raise SystemExit('custom domain already exists')
names = {s for n in m.graph.node for s in list(n.input) + list(n.output)} | {i.name for i in m.graph.initializer}
custom_output, restored, one = ('p1_003_add_one_output', 'p1_003_restored_x', 'p1_003_one')
if names.intersection({custom_output, restored, one}):
    raise SystemExit('probe names collide')
count = 0
for node in m.graph.node:
    for i, value in enumerate(node.input):
        if value == 'x':
            node.input[i] = restored
            count += 1
if count == 0:
    raise SystemExit('feature input has no consumers')
m.graph.node.insert(0, helper.make_node('Sub', [custom_output, one], [restored], name='p1_003_sub_one'))
m.graph.node.insert(0, helper.make_node('AddOne', ['x'], [custom_output], name='p1_003_add_one', domain='asr.poc'))
m.graph.initializer.append(helper.make_tensor(one, TensorProto.FLOAT, [], [1.0]))
m.opset_import.append(helper.make_opsetid('asr.poc', 1))
onnx.checker.check_model(m)
a.output.parent.mkdir(parents=True, exist_ok=True)
a.output.write_bytes(m.SerializeToString())
for label, path in [('source', a.source), ('non_deployable_copy', a.output)]:
    print(f'{label} sha256={hashlib.sha256(path.read_bytes()).hexdigest()} path={path}')
print(f'deployable=false rewired_feature_consumers={count}; float add/sub is not bit-exact')
