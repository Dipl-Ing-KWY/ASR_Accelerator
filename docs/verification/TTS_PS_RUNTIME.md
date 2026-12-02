# P9 中文 TTS 的 PS 侧复跑

独立的 `tts_demo` 从本地冻结 profile 读取模型、词典和规范化规则。它校验整条 UTF-8 请求，保存模型前端生成的实际 token ID，再按段生成单声道 WAV。Windows x64 和 Linux ARM hard-float 共用同一实现。[开发计划](../TTS_DEVELOPMENT_PLAN.md) · [M10 规格](../spec/10_TTS_RUNTIME.md)

## 构建和准备模型

使用 Python 3.11、CMake、Ninja 以及对应工具链。sherpa-onnx v1.12.40 和 ORT 1.24.4 沿用 [P1 来源锁](../../configs/toolchains/p1_003_runtime_sources.json)。TTS 独立构建应用 [前端补丁](../../third_party/patches/sherpa-onnx-v1.12.40-tts-frontend-preflight.patch)，并启用上游的 eSpeak NG 和 Piper phonemize 构建依赖。两套冻结候选均使用随模型发布的普通中文词典和来自 AISHELL3 的三份 FST。运行包只包含模型、tokens、lexicon、date/number/phone FST 和 profile。权重包和依赖的来源、用途及许可证见 [模型来源锁](../../model/metadata/tts/candidate_sources.json) 和 [第三方记录](../../third_party/README.md)。

```powershell
python scripts/build/build_tts.py --target windows-x64 --contract-tests `
    --output-dir build/host/tts_local --toolchain-bin <llvm-mingw/bin> `
    --cmake <cmake.exe> --ninja <ninja.exe>

python scripts/model_preparation/freeze_tts_sources.py --download `
    --candidate aishell3-low --output build/host/tts-aishell
python scripts/model_preparation/freeze_tts_sources.py --download `
    --candidate huayan-x-low --output build/host/tts-huayan
```

ARM32 构建使用相同入口，目标为 `linux-armhf`，工具链为 `arm-linux-gnueabihf-gcc/g++` 所在目录，输出例如 `build/arm/tts_local`。入口记录补丁与源码哈希、配置命令及运行文件哈希。Ninja 重编译时，以同一份 source lock 生成编入程序的模型来源表。若通过 `--cmake-arg` 指向预下载的依赖源目录，复跑需使用与上游 CMake hash 对应的版本。

## 文本到 WAV

输入文件为 UTF-8 字节，无 BOM、NUL 和末尾换行。输出目录必须尚未创建。

```powershell
[IO.File]::WriteAllText((Join-Path $PWD 'build/host/tts-input.txt'), '你好，欢迎使用语音合成。', [Text.UTF8Encoding]::new($false))
& build/host/tts_local/runtime/tts_demo.exe --profile build/host/tts-aishell/profile.json `
    --text-file build/host/tts-input.txt --output build/host/tts-wav
```

成功时先输出完整 `plan`，再输出各段 WAV 和对应的 `segment` 记录。末尾是 `final`。失败返回非零和稳定的 `error.code`。前端失败时可核对 `generate_calls=0` 及输出目录不存在。长文本只在自然标点处分段，单段原文和规范化结果都最多 40 个 Unicode scalar，实际 ID 合计最多 256。无可靠分界的超长段、无法匹配词典的读音和上游内部注音标记会被拒绝。

Linux 运行时将同次构建的共享库放入 `LD_LIBRARY_PATH`，即可用相同参数运行 `tts_demo`。Linux 系统需要提供 `sha256sum`。运行 `tts_engine_contract <profile.json>` 核对引擎取消、PCM 容量与持有生命周期。

## ARM32 探索测量

在设备闲置、采集未启动时运行独立 CPU 测试，记录当时 ASR 是否驻留。使用相同文本和固定 speaker 0、speed 1.0。分别准备 1 线程和 2 线程 profile。运行 `--repeat 3` 会在一个引擎会话里生成三次，分别记录第一次和后续请求。输出的 `init_ms` 包含 profile 校验和模型建构，`generation_ms` 包含合成及 PCM 深拷贝。

- 可以运行 Python 3.11 的 Linux 用 [benchmark_tts.py](../../scripts/benchmark/benchmark_tts.py) 保存各请求、CPU 和资源数据。
- PetaLinux BusyBox 用 [run_target_probe.sh](../../tests/ps_only/tts/run_target_probe.sh) 执行候选与线程对照。每个候选目录中的 1 线程 profile 命名为 `profile.json`，2 线程 profile 命名为 `profile.t2.json`，二者引用同一目录的完全相同资产。QEMU 数据仅做 ELF、库和功能验证。

探索 profile 始终使用 `deployable=false`。实板播放依赖联合镜像中的音频 TX 和数字排空证据，半双工切换依赖 M9 许可及 M11 静止证明。[板级开放项 #14](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/14)

## 已执行验收

- 两个候选通过 Windows x64 的 CLI 和引擎契约验证。非法 UTF-8、资产哈希问题和整个多段计划中的后段 OOV 均有负例证据。[P9-T01](../../reports/P9-T01/20261127-win03-runtime-v2/summary.md)
- 领航者实板运行了两个候选的单线程、双线程对照，每个组合对同一句话合成三次，并保留 WAV 和 CPU、内存采样。[P9-T02](../../reports/P9-T02/20261127-navigator-arm32/summary.md)
- M11.S02 的合成 profile 已验证 8/16 kHz 上采样、向偶舍入、slot 打包和取消/EOF。[T-PLAY-01](../../reports/P9-T04/20261127-synthetic-pcm-final/summary.md)
- M9.V01 的双驻留控制核心已用合成事件验证许可、取消、数字 ACK、静止和关机。[P9-T05](../../reports/P9-T05/20261127-synthetic-mode-reviewed/summary.md)
