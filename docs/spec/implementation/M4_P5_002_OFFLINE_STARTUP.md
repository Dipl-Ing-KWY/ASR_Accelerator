# M4.S01 / P5-002 PS 离线启动校验

本轮实现 M00-IF-007 与 T-RUNTIME-01、T-MODEL-02 的 Windows x64 离线启动子项。运行入口为 `ps/app/runtime/bundle_loader.py`，通过 Python 标准库校验后才启动包内单模式 sherpa 文件程序。原生目标启动器和实际 M5 caps 握手沿用 [M4 父规格](04_ASR_RUNTIME_IMPL.md#m4-s01)。

## 模式与信任锚

- 明确选择 `CPU_ONLY`（原图、无注入）或 `OFFLINE_FIXED`（派生图、显式 PS 投影后端、`asr.test.hal` v1）。`CUSTOM_REF`、`HYBRID`、未知及空模式均在读取包或访问设备前拒绝。本子项不会访问设备、回退模式或在线取资源。
- `manifest.json` 必须与包外另行提供的 `--manifest-sha256` 一致，以小写 64 位十六进制表达。这个值来自调用方信任的发布记录。包内自行修改的摘要与清单无法替代外部锚。按只读、受信目录交接，校验到执行期间禁止替换文件。拒绝符号链接及 Windows reparse point，不宣称防御对受信目录的并发写入。
- `load_bundle(root, manifest_sha256, mode)` 返回冻结配置，字段为 `mode`、`model`、`tokens`、`executable` 和 `runtime_dir`。错误抛出 `BundleError`。CLI 接受 `--bundle`、`--manifest-sha256`、`--mode` 以及互斥的 `--wave` 或 `--validate-only`。失败退出非零且不启动子进程。成功执行时使用已选的绝对资源路径、固定 argv 次序和包内 DLL 目录，继承子进程正常退出码。

## Manifest v1

顶层固定为 `schema_version=1`、`kind="asr_ps_offline"`、`deployable=false`、`target="windows-x64"`、`feature`、`runtime`、`files`。拒绝额外/缺少字段、重复 JSON key、错误类型、宿主不匹配、TBD 与错误版本。

| 字段 | 精确值或来源 |
|---|---|
| `feature` | `{"sample_rate_hz":16000,"feature_dim":80,"sample_format":"f32le","fbank_owner":"sherpa"}` |
| `runtime` | `{"ort_version":"1.24.4","ort_api_version":24,"sherpa_version":"1.12.40","sherpa_commit":"d795ccd164bd2360ffda6c3431b1316e2c898be2","compiler":"clang","compiler_version":"22.1.8","custom_domain":"asr.test.hal","custom_version":1}` |
| `files` | 下表所有固定路径到 `{"bytes":正整数,"sha256":"小写64位十六进制"}` 的映射，每项校验文件的实际字节数和 SHA-256。 |

| 类别 | 固定路径 |
|---|---|
| ONNX 与词表 | `models/original.onnx`、`models/fixed.onnx`、`models/tokens.txt` |
| 投影合同 | `reference/manifest.json`、`reference/projection_config.json`、`reference/out/schedule.json`、`reference/ffn3/schedule.json` |
| 生成元数据 | `reference/hal_projection_tables.inc`、`reference/host_projection_codec.inc`、`reference/fixed_projection_op_shapes.inc` |
| 运行程序和库 | `runtime/asr-sherpa-file.exe`、`runtime/onnxruntime.dll`、`runtime/onnxruntime_providers_shared.dll` |

包内仅允许上述文件、manifest 及所属目录，含额外 DLL 的包拒绝启动。打包入口先复用 M3 的 `validate_bundle` 检查工作表、模型和投影 shape/dtype 约束。对现有参考证据中的原图、派生图与 tokens 哈希分别比对，原图与派生图角色不可交换。运行程序和库来自同一个已验证构建。离线校验不将生成表视为设备编程许可。

打包器消费受信的本机构建记录和产物，检查记录的项目源码和生成表。生成的包外摘要是待验收候选值。将同一个 EXE 和 manifest 用于回放后，验收记录才供运行方信任。

包内文件程序仅接受 `asr-sherpa-file MODE MODEL TOKENS WAVE.f32le`。CPU 模式不构造投影后端。固定模式只建立所选派生图的认知器。用已有 WaveQueue、InferenceWorker 和 sherpa 适配器消费单流 f32le，正常 EOF 时输出 `transcript=`、`decode_calls=` 和 `PASS sherpa file`。Windows 子进程使用精简环境，并按绝对路径启动。先完成所有校验再运行子进程，禁止使用 shell 或按 PATH 搜索程序。

Windows v1 依赖支持应用 UTF-8 代码页的 Windows x64，以及所用 ONNX Runtime SDK 对应的主机 MSVC Redistributable。验证包内 ONNX Runtime DLL 字节，主机系统 CRT 仍由操作系统提供。

独立验证需覆盖两种明确模式的选择、清单和文件损坏、错误 feature/ABI/版本、交换模型、任一工作表和运行库损坏、额外 DLL、未支持模式及拒绝后子进程零启动。Windows 真实回放需比较两种模式与既有锁定转写和 Decode 数。没有实际驱动/FPGA/位流组合证明时，完整 P5-002 与 HYBRID 维持待验。
