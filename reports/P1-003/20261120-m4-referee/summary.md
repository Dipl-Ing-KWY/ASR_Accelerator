# P1-003 / M4 模块裁判记录

后续已补齐 [Windows 实际 sherpa 会话验收](../20261120-sherpa-session-final/summary.md) 和 [最终 ARM32 构建复核](../20261120-armhf-final/summary.md)。下文保留初次裁判时的状态和证据。

日期：2026-11-20。范围：M4.S02、M4.S05 的最小 Custom Op 可行性；关联 M04-IF-001/002、M04-TM-001、T-RUNTIME-01 的 P1-003 子项。板卡不可访问，ARM32 执行与板上 smoke 为 **BLOCKED**；T-RUNTIME-01 整项尚未通过。

## 固定输入与实现

| 项目 | 固定值 / SHA-256 |
|---|---|
| 上游 sherpa-onnx | v1.12.40，commit `d795ccd164bd2360ffda6c3431b1316e2c898be2` |
| ORT SDK | 上游 CMake 选定的 1.24.4；不是 Python venv 中的 1.23.2 |
| 原模型 `model.int8.onnx` | `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a` |
| 原 tokens | `6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd` |
| 原音频 `test_wavs/0.wav` | `668bf8df51a10027b84d5d8816a1ce11ae93545538dc05cfe2aa6811d399c250` |
| 独立最小图 `add_one.onnx` | `ae4908b7f699fbbd9e6bbdc566fd35c92fdeb6a64c1db63c2cb0b6c987f922aa`，`deployable=false` |
| sherpa 专用探针副本 | `5e9f98cc8f2aa923ad8cb129111af5550e406aec09c7fcbc12db2056e8faaaa7`，`deployable=false`；原模型未改写 |
| Custom Op 实现 | `ps/ort_custom_op/pl_custom_op.cc` SHA-256 `19a6ff0da73dd976508aefd9786da4bdfa1b338997600146e0713064d696c317` |
| 固定上游补丁 | `third_party/patches/sherpa-onnx-v1.12.40-zipformer2-ctc-custom-op.patch` SHA-256 `c09eb0dca43c1dbfcba13e2ad135e5ca3b558617a23e9a6914abb6890036f676` |

上游原路径 `sherpa-onnx/csrc/online-zipformer2-ctc-model.cc` 的文件加载构造与内存加载 `Init` 都由同一 `sess_opts_` 创建 `Ort::Session`。补丁在两条路径创建 session 前注册 `asr.poc::AddOne`，将注册对象维持到 session/options 销毁后，使用 `ASR_POC_CUSTOM_OP_DIR` 可选 CMake 接入。干净上游目录执行 `git apply --check <上述补丁>`，退出码 **0**。最小算子逐元素执行 `float32 y=x+1`，仅用于注册可行性，不访问 PL/DMA。

## 主机独立复跑

环境：Windows x64；llvm-mingw Clang 22.1.8；Python 3.11 venv；ORT 1.24.4 Windows SDK。复跑命令（项目根目录）：

```powershell
& tests/ps_only/runtime/custom_op/run_host_probe.ps1 `
  -Python build/host/m3_pc_venv/Scripts/python.exe `
  -Cxx build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe `
  -OrtSdk build/host/p1_003_downloads/onnxruntime-win-x64-MD-Release-1.24.4 `
  -OutputDir build/tests/p1_003_referee_formal_20261120
```

退出码 **0**；[完整日志](host_ort_probe.log)。未注册时 session 构造因 `asr.poc:AddOne` 缺失而失败；注册后两次 Run 共 8 个 float32 输出、shape、dtype 与独立 `x+1` 参考一致，Compute 计数从 0 到 2。脚本将匹配 ORT DLL 放于测试程序旁，避免本机 System32 旧版 DLL 抢先加载。此项证明主机 ORT 算子真实执行，不能代替 sherpa 或 ARM32 执行。

原模型 CPU baseline 使用未修改 sherpa v1.12.40 C API runner：

```powershell
& build/tests/p1_003_sherpa_unpatched_20261120/sherpa_probe.exe `
  model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx `
  model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/tokens.txt `
  model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/test_wavs/0.wav
```

退出码 **0**；`decode_calls=9`；文本为“对我做了介绍那么我想说的是呢大家如果对我的研究感兴趣呢”；[日志](host_sherpa_original.log)。该 baseline 不包含 Custom Op。

## ARM32 编译与边界

工具链：Vivado 2025.2 内 `arm-linux-gnueabihf-gcc/g++` GCC 13.4.0。用固定 sherpa C API 头和 `-std=c11 -Wall -Wextra -Werror` 将 `tests/ps_only/runtime/custom_op/sherpa_probe.c` 分别链接官方发布包 C API `.so` 与补丁构建的 `build/host/p1_arm/runtime/libsherpa-onnx-c-api.so`，两次退出码均为 **0**，产物在 `build/tests/p1_003_arm_referee/`。用 `-std=c++17 -O2 -Wall -Wextra -Werror -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard` 将 `test_add_one.cc` 与 `pl_custom_op.cc` 链接 ARM ORT 1.24.4，退出码 **0**，产物 `test_add_one_a9`。未加 `-mcpu=cortex-a9` 的探索性链接因 64-bit atomic 需 `-latomic` 而失败；指定目标 CPU 后重链成功且不依赖 `libatomic`。

`readelf` 显示交叉产物为 ELF32 ARM EABI5 hard-float；[patched runner ELF 头](arm_elf_header.log)与[checker 动态依赖](arm_checker_dynamic.log)已留存。ARM 产物仅已编译/链接，未在 ARM 主机或板卡运行；板卡 rootfs/libc、实际动态加载和原模型/探针图运行仍待板上核实。根任务的 ARM 构建矩阵和聚合报告另行记录。

## 裁定

- **PASS（主机分项）**：M4.S05 最小 ORT Custom Op 注册、缺注册拒绝、正确输出与真实调用计数；未改原模型 sherpa CPU baseline。
- **BUILD_PASS / NOT_RUN（ARM 分项）**：ARM32 checker 与 sherpa C API runner 已交叉链接，未执行。
- **待验证**：补丁版 sherpa 对非部署探针副本的实际 Forward/调用计数和原模型对照；板上 smoke、完整三模式/错误负例属于后续 P1-003/P5 范围。不得将这份主机与交叉编译证据记作 T-RUNTIME-01 整项 PASS。
