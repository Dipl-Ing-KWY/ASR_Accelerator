"""Run real ORT CPU Custom Op sessions over an explicitly injected HOST matrix port."""
import argparse
from pathlib import Path
import os
import subprocess
import sys
import numpy as np
import onnx
from onnx import TensorProto as T, helper as h, numpy_helper

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/v06-ps'
FIX=ROOT/'reports/P7-001/20261201-u2-t5-byte-02'
TABLES=ROOT/'reports/P7-001/20261201-u2/generated'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ort-include',required=True,type=Path)
    p.add_argument('--ort-lib',required=True,type=Path)
    args=p.parse_args()
    lib=args.ort_lib.resolve()
    gen=OUT/'generated'
    gen.mkdir(parents=True,exist_ok=True)
    subprocess.run([sys.executable,ROOT/'scripts/model_preparation/render_matrix_job_v1.py',
                    gen/'matrix_job_nodes.inc'],check=True)
    # The archived T5 rows predate the explicit t5_adapter bool.
    old=(TABLES/'fixed_projection_op_shapes.inc').read_text()
    (gen/'fixed_projection_op_shapes.inc').write_text(old.replace('", {','", true, {'))
    for i,k in [(1,2432),(2,640)]:
        prefix=f'p{i}'
        b=np.fromfile(FIX/f'{prefix}.b.bin','i1').reshape(k,192)
        b.tofile(OUT/f'{prefix}.b')
        a=np.fromfile(FIX/f'{prefix}.a.bin','u1').reshape(32,k)
        za=int((FIX/f'{prefix}.za.txt').read_text())
        dims=[1,32,k] if i==1 else [32,1,k]
        op=h.make_node('FixedMatMulInteger',['A','B','Za','Zb'],['Y'],domain='asr.test.hal')
        graph=h.make_graph([op],prefix,[h.make_tensor_value_info('A',T.UINT8,dims),
                    h.make_tensor_value_info('Za',T.UINT8,[])],
                    [h.make_tensor_value_info('Y',T.INT32,dims[:2]+[192])],
                    [numpy_helper.from_array(b,'B'),numpy_helper.from_array(np.array(0,'i1'),'Zb')])
        model=h.make_model(graph,opset_imports=[h.make_opsetid('',17),h.make_opsetid('asr.test.hal',1)])
        onnx.save(model,OUT/f'{prefix}.onnx')
        for j,values in enumerate([a,np.bitwise_xor(a,91)]):
            values.tofile(OUT/f'{prefix}.{j}.a')
            ((values.astype('i8')-za-j)@b.astype('i8')).astype('<i4').tofile(OUT/f'{prefix}.{j}.c')
    sources=['ps/ort_custom_op/fixed_projection_op.cc','ps/pl_hal/job_planner.cc',
             'ps/pl_hal/matrix_job_backend.cc','tests/ps_only/runtime/custom_op/test_matrix_jobs.cc']
    subprocess.run(['c++','-std=c++17','-O2','-pthread','-DASR_MATRIX_HOST_DEV',
                    '-I'+str(args.ort_include.resolve()),'-I'+str(gen),'-I'+str(TABLES),
                    '-Ips/include','-Ips/driver','-Ips/pl_hal','-Ips/ort_custom_op',*sources,lib,'-o',OUT/'matrix_jobs'],
                   cwd=ROOT,check=True)
    # A pip wheel can carry the versioned library without its SONAME link.
    link=OUT/'libonnxruntime.so.1'
    if link.is_symlink():
        link.unlink()
    link.symlink_to(lib)
    env=dict(os.environ,LD_LIBRARY_PATH=os.pathsep.join([str(OUT),str(lib.parent),
                                                          os.environ.get('LD_LIBRARY_PATH','')]))
    subprocess.run([OUT/'matrix_jobs'],cwd=OUT,env=env,check=True)


if __name__=='__main__':
    main()
