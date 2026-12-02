"""Check the compact candidate's CPU graph and the frozen integer boundaries."""
import argparse
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto, helper, numpy_helper


def main():
    parser = argparse.ArgumentParser()
    for key in ("model", "bundle", "capture", "session-inputs", "oracle"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    graph_path = args.bundle / "model.w4_cpu_reference.onnx"
    source = onnx.load(args.model)
    candidate = onnx.load(graph_path)
    initializers = {x.name: x for x in candidate.graph.initializer}
    original = {x.name: x for x in source.graph.initializer}
    assert set(initializers) == set(original)
    nodes = {n.name:n for n in candidate.graph.node}
    exact = set()
    capture = np.load(args.capture, allow_pickle=False)
    golden = (args.oracle / "golden.bin").read_bytes()
    for index, (key,name,width) in enumerate((
        ("out","/out/MatMul_quant",2432),
        ("ffn","/feed_forward3/out_proj/MatMul_quant",640),
    )):
        n = nodes[name]
        weight, zb = (initializers[n.input[i]] for i in (1,3))
        weight_data = numpy_helper.to_array(weight)
        assert weight_data.shape == (width, 192) and np.all((weight_data >= -8) & (weight_data <= 7))
        scale_name = next(i for i in nodes[name+"_scales_mul"].input if i in initializers)
        scale = numpy_helper.to_array(initializers[scale_name])
        assert scale.shape == (192,) and scale.dtype == np.float32 and (scale > 0).all()
        comparable = [
            helper.make_tensor_value_info(n.input[0], TensorProto.UINT8, [32, width]),
            helper.make_tensor_value_info(n.input[2], TensorProto.UINT8, []),
        ]
        output = helper.make_tensor_value_info(n.output[0], TensorProto.INT32, [32,192])
        model = helper.make_model(helper.make_graph([n], "T4 frozen INT32 boundary", comparable, [output],
                                                    initializer=[weight,zb]), opset_imports=source.opset_import)
        model.ir_version = source.ir_version
        session = ort.InferenceSession(model.SerializeToString(), providers=["CPUExecutionProvider"])
        result, = session.run(None, {n.input[0]:capture[key+"_a"].reshape(32,width),
                                     n.input[2]:capture[key+"_za"]})
        tiled = b"".join(result[m:m+16,c:c+32].astype("<i4").tobytes()
                         for m in range(0,32,16) for c in range(0,192,32))
        assert tiled == golden[index*24576:(index+1)*24576], name
        exact.update((weight.name,scale_name))

    touched = {name for name in original if original[name].SerializeToString() != initializers[name].SerializeToString()}
    assert touched == exact
    assert [n.SerializeToString() for n in candidate.graph.node] == [n.SerializeToString() for n in source.graph.node]
    with np.load(args.session_inputs, allow_pickle=False) as sample:
        session = ort.InferenceSession(str(graph_path), providers=["CPUExecutionProvider"])
        values = session.run(None, {v.name:sample[v.name] for v in session.get_inputs()})
    assert all(np.isfinite(y).all() for y in values)
    print(f"PASS T4 ORT {ort.__version__}: both frozen INT32 boundaries and full encoder invocation ({len(values)} outputs)")


if __name__ == "__main__":
    main()
