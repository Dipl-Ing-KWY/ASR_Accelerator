#!/usr/bin/env python3
"""Generate the non-deployable T-RUNTIME-01 custom-op probe graph."""
import argparse
import hashlib
from pathlib import Path
import onnx
from onnx import TensorProto, helper

p = argparse.ArgumentParser()
p.add_argument('output', type=Path)
a = p.parse_args()
x = helper.make_tensor_value_info('x', TensorProto.FLOAT, [4])
y = helper.make_tensor_value_info('y', TensorProto.FLOAT, [4])
graph = helper.make_graph([helper.make_node('AddOne', ['x'], ['y'], domain='asr.poc')], 'non_deployable_custom_op_probe', [x], [y])
model = helper.make_model(graph, producer_name='T-RUNTIME-01 independent test', opset_imports=[helper.make_opsetid('', 13), helper.make_opsetid('asr.poc', 1)])
model.ir_version = 8
onnx.checker.check_model(model)
if a.output.exists():
    raise SystemExit(f'refusing to overwrite {a.output}')
a.output.parent.mkdir(parents=True, exist_ok=True)
a.output.write_bytes(model.SerializeToString())
print(f'deployable=false sha256={hashlib.sha256(a.output.read_bytes()).hexdigest()} path={a.output}')
