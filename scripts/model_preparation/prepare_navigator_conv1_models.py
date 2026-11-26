"""Prepare paired Conv1 streaming graphs over the frozen dual-PL baseline."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import onnx
from onnx import helper, numpy_helper

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
from build_navigator_serial_autologin import copy_commands, literal_command


BASE_SHA = "82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6"
PREFIX = "asr_pointwise_conv1_"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def single(items):
    item, = items
    return item


def common_prefix(source, target, offset, cursor):
    low, high = 0, min(len(source) - offset, len(target) - cursor)
    while low < high:
        length = (low + high + 1) // 2
        if source[offset:offset + length] == target[cursor:cursor + length]:
            low = length
        else:
            high = length - 1
    return low


def write_board_delta(source_path, target_path, script):
    """Reuse unchanged model bytes already staged on the serial-only board."""
    source, target = source_path.read_bytes(), target_path.read_bytes()
    commands = []
    offset = cursor = 0
    while cursor < len(target):
        anchor = target[cursor:cursor + 48]
        location = source.find(anchor, offset, offset + 262144) if len(anchor) == 48 else -1
        if location >= 0:
            size = common_prefix(source, target, location, cursor)
            commands.extend(copy_commands(location, size))
            cursor += size
            offset = location + size
        else:
            end = min(cursor + 512, len(target))
            commands.append(literal_command(target[cursor:end]))
            cursor = end
    body = ["#!/bin/sh", "set -euC", 'test "$#" = 2', 'image=$1', 'out=$2',
            'test ! -e "$out"', f'printf \'%s  %s\\n\' {sha(source_path)} "$image" | sha256sum -c',
            "{", *("    " + cmd for cmd in commands), '} > "$out"',
            f'printf \'%s  %s\\n\' {sha(target_path)} "$out" | sha256sum -c', ""]
    script.write_text("\n".join(body), encoding="ascii", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dual-model", type=Path, required=True)
    parser.add_argument("--offline-conv1", type=Path, required=True)
    parser.add_argument("--offline-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(args.offline_report.read_bytes())
    if sha(args.dual_model) != BASE_SHA or sha(args.offline_conv1) != report["graph"]["sha256"]:
        raise ValueError("candidate or dual graph differs from archived evidence")
    base = onnx.load(args.dual_model, load_external_data=False)
    offline = onnx.load(args.offline_conv1, load_external_data=False)
    index = single(i for i, n in enumerate(base.graph.node) if n.name == "/pointwise_conv1/Conv")
    fixed = ("asr.test.hal", "FixedMatMulInteger")
    if sum((n.domain, n.op_type) == fixed for n in base.graph.node) != 2:
        raise ValueError("baseline must contain exactly two fixed PL projections")
    original = base.graph.node[index]
    if original.op_type != "Conv" or original.domain or len(original.input) != 3:
        raise ValueError("unexpected original Conv1 node")
    replacement = [copy.deepcopy(n) for n in offline.graph.node if n.name.startswith(PREFIX)]
    expected = ["Transpose", "DynamicQuantizeLinear", "MatMulInteger", "Cast", "Mul", "Mul", "Add", "Transpose"]
    if ([n.op_type for n in replacement] != expected or any(n.domain for n in replacement) or
            list(replacement[0].input) != [original.input[0]] or
            replacement[6].input[1] != original.input[2] or list(replacement[-1].output) != list(original.output)):
        raise ValueError("offline replacement differs from original Conv1 edges")
    new_initializers = [n for n in offline.graph.initializer if n.name.startswith(PREFIX)]
    if {n.name for n in new_initializers} != {PREFIX + key for key in ("w", "sw", "zb")}:
        raise ValueError("offline Conv1 initializer identity differs")
    matmul = replacement[2]
    a = PREFIX + "a3"
    c = PREFIX + "c3"
    ashape = PREFIX + "a_shape"
    cshape = PREFIX + "c_shape"
    before = helper.make_node("Reshape", [matmul.input[0], ashape], [a], name=PREFIX + "reshape_a")
    after = helper.make_node("Reshape", [c, cshape], [matmul.output[0]], name=PREFIX + "reshape_c")
    matmul.input[0] = a
    matmul.output[0] = c
    new_nodes = [*replacement[:2], before, matmul, after, *replacement[3:]]
    out = args.output_dir
    out.mkdir(parents=True)
    cpu = out / "model.conv1-cpu.onnx"
    pl = out / "model.conv1-pl.onnx"
    del base.graph.node[index]
    for i, node in enumerate(new_nodes):
        base.graph.node.insert(index + i, node)
    base.graph.initializer.extend((*new_initializers,
        numpy_helper.from_array(np.array([1, 608, 128], dtype=np.int64), ashape),
        numpy_helper.from_array(np.array([1, 32, 19, 384], dtype=np.int64), cshape)))
    onnx.checker.check_model(base)
    onnx.save(base, cpu)
    target = base.graph.node[index + 3]
    target.domain, target.op_type = fixed
    onnx.checker.check_model(base)
    onnx.save(base, pl)
    target.ClearField("domain")
    target.op_type = "MatMulInteger"
    if base.SerializeToString() != cpu.read_bytes():
        raise ValueError("paired graphs differ outside the Conv1 MatMulInteger backend")
    (out / "pointwise_conv1_models.inc").write_text(
        f'static constexpr char kConvCpuModelSha[] = "{sha(cpu)}";\n'
        f'static constexpr char kConvPlModelSha[] = "{sha(pl)}";\n', encoding="ascii", newline="\n")
    for model in (cpu, pl):
        write_board_delta(args.dual_model, model, out / (model.stem + ".sh"))


if __name__ == "__main__":
    main()
