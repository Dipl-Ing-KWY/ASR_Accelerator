"""Replace approved MatMulInteger nodes in the frozen model, host reference only."""
import argparse
import hashlib
import json
import pathlib
import onnx
from onnx import TensorProto, helper, numpy_helper
from fixed_projection_config import CONFIG, load_projection_config

SHA256 = '68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a'
NAME = '/out/MatMul_quant'
INPUTS = ['/Reshape_output_0_quantized', 'onnx::MatMul_9146_quantized',
          '/Reshape_output_0_zero_point', 'onnx::MatMul_9146_zero_point']
OUTPUTS = ['/out/MatMul_output_0_output_quantized']
BOUNDARIES = {
    NAME: (INPUTS, OUTPUTS),
    '/feed_forward3/out_proj/MatMul_quant': (
        ['/feed_forward3/out_proj/Sub_2_output_0_quantized', 'onnx::MatMul_9247_quantized',
         '/feed_forward3/out_proj/Sub_2_output_0_zero_point', 'onnx::MatMul_9247_zero_point'],
        ['/feed_forward3/out_proj/MatMul_output_0_output_quantized'])}

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=pathlib.Path, required=True)
    parser.add_argument('--output-dir', type=pathlib.Path, required=True)
    parser.add_argument('--contract', type=pathlib.Path, required=True, action='append')
    args = parser.parse_args()
    source = args.model.resolve(strict=True)
    if digest(source) != SHA256:
        raise ValueError('source SHA-256 does not match frozen model')
    config = load_projection_config()
    shapes = {block['node']: block for block in config['blocks']}
    if len(args.contract) not in (1, 2):
        raise ValueError('one or two contracts required')
    contracts = []
    for path in args.contract:
        contract_path = path.resolve(strict=True)
        contract = json.loads(contract_path.read_text(encoding='utf-8-sig'))
        boundary = contract.get('boundary', {})
        name = boundary.get('node')
        if name not in BOUNDARIES or any(c[0] == name for c in contracts):
            raise ValueError('unsupported or duplicate contract node')
        inputs, outputs = BOUNDARIES[name]
        block = shapes[name]
        a_shape, b_shape, y_shape = (block[key] for key in ('a_shape', 'b_shape', 'y_shape'))
        expected_inputs = [('uint8', a_shape), ('int8', b_shape), ('uint8', []), ('int8', [])]
        actual_inputs = boundary.get('inputs', [])
        actual_outputs = boundary.get('outputs', [])
        if ('reference_config' in contract and contract['reference_config'].get('sha256') != digest(CONFIG)):
            raise ValueError('numeric contract projection configuration hash mismatch')
        if (contract.get('schema_version') != 1 or
            contract.get('source_model', {}).get('sha256') != SHA256 or
            contract.get('scope') != 'host_cpu_reference_only' or contract.get('deployable') is not False or
            boundary.get('source_op') != 'ai.onnx::MatMulInteger' or
            boundary.get('replacement') != 'asr.ref::FixedMatMulInteger' or
            boundary.get('custom_domain_version') != 1 or
            len(actual_inputs) != 4 or len(actual_outputs) != 1 or
            actual_inputs[3].get('source') != 'initializer' or actual_inputs[3].get('value') != 0 or
            any((entry.get('name'), entry.get('dtype'), entry.get('shape')) != (tensor, dtype, shape)
                for entry, tensor, (dtype, shape) in zip(actual_inputs, inputs, expected_inputs)) or
            (actual_outputs[0].get('name'), actual_outputs[0].get('dtype'), actual_outputs[0].get('shape')) !=
                (outputs[0], 'int32', y_shape)):
            raise ValueError('numeric contract does not match approved source and boundary')
        contracts.append((name, contract_path))
    if len(contracts) == 1 and contracts[0][0] != NAME:
        raise ValueError('single contract must select the legacy output projection')
    output_dir = args.output_dir.resolve()
    model_out = output_dir / 'model.fixed_ref.onnx'
    record_out = output_dir / 'arithmetic_record.json'
    if source in (model_out, record_out) or model_out.exists() or record_out.exists():
        raise ValueError('refusing to overwrite source or existing outputs')
    model = onnx.load(source, load_external_data=False)
    if any(t.data_location == TensorProto.EXTERNAL for t in model.graph.initializer):
        raise ValueError('external data unsupported')
    weights = {t.name: t for t in model.graph.initializer}
    if any(x.domain == 'asr.ref' for x in model.opset_import):
        raise ValueError('asr.ref already present')
    for name, _ in contracts:
        inputs, outputs = BOUNDARIES[name]
        b_shape = shapes[name]['b_shape']
        nodes = [n for n in model.graph.node if n.name == name]
        if len(nodes) != 1:
            raise ValueError('expected exactly one named node')
        node = nodes[0]
        if node.domain not in ('', 'ai.onnx') or node.op_type != 'MatMulInteger' or list(node.input) != inputs or list(node.output) != outputs or node.attribute:
            raise ValueError('unexpected original node contract')
        b, zp = weights[inputs[1]], weights[inputs[3]]
        if b.data_type != TensorProto.INT8 or list(b.dims) != b_shape or zp.data_type != TensorProto.INT8 or list(zp.dims) or numpy_helper.to_array(zp).item() != 0:
            raise ValueError('unexpected B tensor or zero point')
        node.domain = 'asr.ref'
        node.op_type = 'FixedMatMulInteger'
    model.opset_import.append(helper.make_opsetid('asr.ref', 1))
    onnx.checker.check_model(model)
    output_dir.mkdir(parents=True, exist_ok=True)
    onnx.save_model(model, model_out)
    record = {
        'status': 'host_cpu_reference_only', 'deployable': False,
        'source_sha256': SHA256, 'rewritten_sha256': digest(model_out),
        'replacement': 'asr.ref::FixedMatMulInteger',
        'custom_domain_version': 1, 'reference_version': len(contracts)
    }
    if len(contracts) == 1:
        record['numeric_contract_sha256'] = digest(contracts[0][1])
        record['source_node'] = contracts[0][0]
    else:
        record['nodes'] = [{'source_node': name, 'numeric_contract_sha256': digest(path)}
                           for name, path in contracts]
        record['projection_config_sha256'] = digest(CONFIG)
    record_out.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    print(f'{model_out}\n{record_out}')

if __name__ == '__main__':
    main()
