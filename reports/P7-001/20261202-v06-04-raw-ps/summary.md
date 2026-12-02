# V06-04 HOST software milestone

Baseline 33a63df. Four real ORT calls exercise OUT and FFN3 on two activation/zero-point inputs each. A test transport supplies CPU-computed private C. The independent NumPy INT64 oracle checks every output. The deployment build retains packet submission. The new path requires an explicitly injected matrix backend and ASR_MATRIX_HOST_DEV.

From the repository root with the pinned 1.24.4 headers, host runtime library, NumPy and ONNX installed:

```sh
PYTHONPATH=build/v06-ps/deps/python python scripts/verification/run_matrix_jobs.py --ort-include build/v06-ps/deps/onnxruntime-linux-arm-1.24.4/include --ort-lib build/v06-ps/deps/python/onnxruntime/capi/libonnxruntime.so.1.24.4
```

[host.log](host.log) records HOST transfer counts and timing including scalar emulation. [arm.log](arm.log) records ARMv7 hard-float relocatable objects. Actual kernel integration, DMA cache maintenance, device C writeback, IRQ retirement, and board/performance evidence are outstanding. Host timeout quarantine exercises the ownership contract.

The optional full-projection read-path simulation uses the six p{1,2}.{a,b,c}.hex fixtures from scripts/verification/run_matrix_raw_loader.py. On Windows use a disposable copy of the verified matrix_mover project:

```sh
vivado -mode batch -source scripts/verification/xsim_matrix_projection_input.tcl -tclargs <matrix.xpr> <matrix_mover.veo> <fixture_directory>
```

The local behavioral regression matched 6144 outputs per node. Windows simulation of this full input configuration is pending. V06-03 OOC results are pending.
