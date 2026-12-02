import hashlib, json
from pathlib import Path
import numpy as np
import onnx
from onnx import numpy_helper

ROOT=Path('D:/Github_Project/ASR_Accelerator-int8-util-20261201')
OUT=ROOT/'reports/P7-001/20261201-u2-validation-final/t5-case-06db'
model=Path('D:/Github_Project/ASR_Accelerator/model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx')
capture_path=Path('D:/Github_Project/ASR_Accelerator/build/tests/navigator-16x16-candidate/capture.npz')
manifest_path=Path('D:/Github_Project/ASR_Accelerator/build/tests/navigator-16x16-candidate/manifest.json')
input_path=ROOT/'reports/P7-001/20261201-u2-t5-byte-02/oracle/input.bin'
ledger_path=ROOT/'reports/P7-001/20261201-u0a-int8/raw/ledger.json'
table_source=Path('D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t5/build/t5-product-final/hal_projection_tables.inc')
def sha(b): return hashlib.sha256(b).hexdigest()
def readhash(p): return sha(p.read_bytes())
def write(path, data): path.write_bytes(data)
manifest=json.loads(manifest_path.read_text())
ledger=json.loads(ledger_path.read_text())
stream=input_path.read_bytes()
assert len(stream)==ledger['tx_bytes']==1278336
assert sha(stream)==ledger['input_sha256']=='ccfe2b85f94f8248a55e5154ba9cef44398d4ecc7c253c47509f2848e10c5132'
assert readhash(table_source)=='fe917e8f2414554958a683e5c25aada9379a36e70c4627540e17ee0b40bd8674'
model_proto=onnx.load(str(model), load_external_data=True)
weights={item.name:numpy_helper.to_array(item) for item in model_proto.graph.initializer}
capture=np.load(capture_path)
blocks={block['name']:block for block in manifest['blocks']}
for node,name,prefix,k in [('p1','p1','p1',2432),('p2','p2','p2',640)]:
    block=blocks[name]
    a=np.asarray(capture[prefix+'_a'],dtype=np.uint8).reshape(32,k)
    za=int(capture[prefix+'_za'])
    b=np.asarray(weights[block['weight_name']],dtype=np.int8)
    assert b.shape==(k,192)
    assert a.size==int(np.prod(block['a_shape']))
    assert za==block['za']
    write(OUT/f'{name}.a.bin',a.tobytes(order='C'))
    write(OUT/f'{name}.b.bin',b.tobytes(order='C'))
    alt=np.bitwise_xor(a,np.uint8(0x5a))
    alt_za=za^0xa5
    write(OUT/f'{name}.alt-a.bin',alt.tobytes(order='C'))
    records=[w for w in ledger['works'] if w['node']==node]
    assert len(records)==24
    begin=min(w['tx_offset'] for w in records)
    end=max(w['tx_offset']+w['tx_bytes'] for w in records)
    original=bytearray()
    changed=bytearray()
    cursor=begin
    for w in records:
        start=w['tx_offset']; size=w['tx_bytes']
        assert start==cursor
        packet=bytearray(stream[start:start+size]); assert len(packet)==size
        changed_packet=bytearray(packet)
        changed_packet[0]=alt_za
        if w['mode']=='FILL':
            m0=w['m0']
            for slice_index,k0 in enumerate(range(0,k,64)):
                chunk=alt[m0:m0+16,k0:k0+64].tobytes(order='C')
                at=8+slice_index*(16*64+64*16)
                changed_packet[at:at+len(chunk)]=chunk
        elif w['mode']!='HIT':
            raise AssertionError(w['mode'])
        original.extend(packet); changed.extend(changed_packet)
        cursor+=size
    assert cursor==end
    assert len(original)==end-begin
    write(OUT/f'{name}.expected.bin',bytes(original))
    write(OUT/f'{name}.alt-expected.bin',bytes(changed))
    assert bytes(original)==stream[begin:end]
# independent per-work segmentation must cover p1 then p2 contiguously
p1=[w for w in ledger['works'] if w['node']=='p1']; p2=[w for w in ledger['works'] if w['node']=='p2']
assert p1[0]['tx_offset']==0 and p2[0]['tx_offset']==sum(w['tx_bytes'] for w in p1)
write(OUT/'hal_projection_tables.inc',table_source.read_bytes())
info={
 'snapshot_commit':'06db1b7e3f45a6fdff496fda555b02afb5a485e0',
 'model_sha256':readhash(model),'capture_sha256':readhash(capture_path),
 'candidate_manifest_sha256':readhash(manifest_path),'u0a_ledger_sha256':readhash(ledger_path),
 'u0a_input_sha256':sha(stream),'t5_hal_table_sha256':readhash(table_source),
 'work_count':ledger['work_count'],'fill_count':ledger['fill_count'],'hit_count':ledger['hit_count'],
 'tx_bytes':ledger['tx_bytes'],'rx_bytes':ledger['rx_bytes'],
 'projections':{name:{'za':int(capture[prefix+'_za']),'a_sha256':readhash(OUT/f'{name}.a.bin'),
   'b_sha256':readhash(OUT/f'{name}.b.bin'),'expected_sha256':readhash(OUT/f'{name}.expected.bin'),
   'alternate_expected_sha256':readhash(OUT/f'{name}.alt-expected.bin'),
   'tx_bytes':len((OUT/f'{name}.expected.bin').read_bytes())} for name,prefix in [('p1','p1'),('p2','p2')]}
}
(OUT/'fixture.json').write_text(json.dumps(info,indent=2)+'\n')
print(json.dumps(info,indent=2))

