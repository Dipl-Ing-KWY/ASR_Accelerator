# P1-003 最小 Custom Op 复跑入口

覆盖 M4.S02、M4.S05 的最小注册路径，关联 M04-IF-001、M04-IF-002、M04-TM-001 与 T-RUNTIME-01。Windows 和领航者 ARM32 PetaLinux 2025.2 已执行真实 sherpa 会话。两图识别文本与 PC 基线逐字节一致，均解码 9 次。探针图的 AddOne 调用序列为 1 至 9。[Windows 验收](../../reports/P1-003/20261120-sherpa-session-final/summary.md) · [ARM32 构建验收](../../reports/P1-003/20261120-armhf-final/summary.md) · [首启镜像构建与读回](../../reports/P1-003/20261121-navigator-petalinux/summary.md) · [板上预检及测试包](../../reports/P1-003/20261122-arm32-board-preflight/summary.md) · [板上实测](../../reports/P1-003/20261122-arm32-board-smoke/summary.md)

## 固定组合

| 组件 | Windows 原型 | ARM32 候选 |
|---|---|---|
| sherpa | v1.12.40，`d795ccd164bd2360ffda6c3431b1316e2c898be2` | 同一 commit 和注册补丁 |
| ORT | 1.24.4，C API 24，CPU EP，Windows MD Release SDK | 同版本 ARM Linux CPU EP 共享库，ARMv7 NEON hard-float |
| C/C++ | LLVM-MinGW Clang 22.1.8，Windows x64 UCRT | Vivado 2025.2 内 GCC 13.4.0，Cortex-A9 sysroot |
| 目标 libc 观察 | ORT、sherpa 及 LLVM 运行库与 smoke 程序同目录 | 候选要求 `/lib/ld-linux-armhf.so.3` 以及 `GLIBC_2.38`、`GLIBCXX_3.4.32`。实板可用版本待核对 |

固定源 URL 与 SHA-256 见[依赖锁](../../configs/toolchains/p1_003_runtime_sources.json)。构建器在工作副本应用注册补丁。Windows 的 `setlinebuf` 兼容修正单独存档。固定版本的 simple-sentencepiece、kaldifst、OpenFst 的编译器适配与 kaldifst 文件句柄拼写修正留在构建入口，并校验原归档哈希。[构建入口](../../scripts/build/build_p1_003_sherpa.py) · [Windows 补丁](../../third_party/patches/sherpa-onnx-v1.12.40-mingw.patch)

## Windows 主机复跑

从项目根目录执行。Python 3.11 环境沿用[PC 依赖配置](../../scripts/build/requirements-m3-pc-win64.txt)。工具和 repo 路径按本机安装调整，每次指定新的 `build/` 和 `reports/` 目录。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$clang = 'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin'
$cmake = 'D:/vivado/2025.2/tps/win64/cmake-3.24.2/bin/cmake.exe'
$ninja = (Get-Command ninja.exe).Source
$win = 'build/host/p1_003_windows_replay'
& $py scripts/build/build_p1_003_sherpa.py --target windows-x64 --output-dir $win `
    --toolchain-bin $clang --cmake $cmake --ninja $ninja `
    '--cmake-arg=-DCMAKE_CXX_FLAGS_RELEASE=-O1 -DNDEBUG'
if ($LASTEXITCODE -ne 0) { throw 'Windows library build failed' }
$source = (Get-ChildItem "$win/src" -Directory | Select-Object -First 1).FullName
$sdk = (Get-ChildItem "$win/sdk" -Directory | Select-Object -First 1).FullName
$smoke = "$win/smoke"
New-Item -ItemType Directory $smoke | Out-Null
Copy-Item "$win/runtime/*.dll","$clang/libc++.dll","$clang/libunwind.dll","$clang/libwinpthread-1.dll" $smoke
& "$clang/clang.exe" -std=c11 -Wall -Wextra -Werror -I $source `
    tests/ps_only/runtime/custom_op/sherpa_probe.c "$win/runtime/libsherpa-onnx-c-api.dll.a" `
    -o "$smoke/sherpa_probe.exe"
if ($LASTEXITCODE -ne 0) { throw 'Windows smoke runner compile failed' }
$model = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
& $py -X utf8 tests/ps_only/runtime/custom_op/run_sherpa_session_smoke.py `
    --runner "$smoke/sherpa_probe.exe" --model-dir $model `
    --golden reports/P1-002/20261120-m3-referee-trace-final/trace_stream.json `
    --output-dir reports/P1-003/patched-sherpa-replay
& tests/ps_only/runtime/custom_op/run_host_probe.ps1 -Python $py -Cxx "$clang/clang++.exe" `
    -OrtSdk $sdk -OutputDir build/tests/p1_003_ort_replay
```

预期原图与探针图均产生相同文本及 9 次 decode。探针图有 9 条 `ASR_POC AddOne compute`，原图为 0。直接 ORT 验证要求缺注册时建 session 失败，注册后按独立参考检验输出。可用 `--unpatched-runner` 加入官方发行库构建的对照程序，先确认原图成功，再验证探针图退出非零。

## ARM32 交叉构建和目标烟测

```powershell
$arm = 'D:/vivado/2025.2/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin'
$cross = 'build/host/p1_003_arm_replay'
& $py scripts/build/build_p1_003_sherpa.py --target linux-armhf --output-dir $cross `
    --toolchain-bin $arm --cmake $cmake --ninja $ninja
if ($LASTEXITCODE -ne 0) { throw 'ARM32 library build failed' }
$source = (Get-ChildItem "$cross/src" -Directory | Select-Object -First 1).FullName
$rt = (Resolve-Path "$cross/runtime").Path
& "$arm/arm-linux-gnueabihf-gcc.exe" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard `
    -std=c11 -Wall -Wextra -Werror -I $source tests/ps_only/runtime/custom_op/sherpa_probe.c `
    "$rt/libsherpa-onnx-c-api.so" "-Wl,-rpath-link,$rt" -o "$cross/sherpa_probe_arm"
```

板卡可访问后，先读取实际 `uname -m`、动态加载器和 libc/libstdc++ 符号版本。核对哈希后转移 smoke 程序、`runtime/` 中的两个 `.so`、原模型/tokens/WAV 和 PC 生成的探针图。在目标机的 smoke 工作目录以同一音频运行下列命令并保留 stdout、stderr 与退出码。

```bash
export LD_LIBRARY_PATH="$PWD/runtime${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export ASR_POC_TRACE=1
./sherpa_probe_arm model.int8.onnx tokens.txt 0.wav
./sherpa_probe_arm sherpa_probe.onnx tokens.txt 0.wav
```

复用 Windows 判据验收真实 ARM32 会话后，再进入 P1-004。两份探针图均带 `deployable=false` 的运行证据，首个加速子图及量化部署合同由 P1-005/006 继续确定。
