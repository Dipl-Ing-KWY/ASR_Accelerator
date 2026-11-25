# P1-004 构建与板上复跑

使用 P1-003 冻结的 sherpa-onnx v1.12.40 源码、注册补丁、ORT 1.24.4 ARM hard-float SDK 和 Vivado 2025.2 ARM GCC 13.4。P1-004 在独立源码树中将 inter-op 配置固定为 1，并增加只在显式设置 `ASR_ORT_PROFILE_PREFIX` 时启用的 ORT profiling。P1-003 的源码树和现有产物继续用于原板测复跑。[P1-003 构建参数与身份](../../P1-003/20261120-armhf-final/build_manifest.json) · [P1-004 补丁](../../../third_party/patches/p1_004_sherpa_arm_profile.patch) · [独立 runner 编译参数](referee-build-argv.json) · [源码和 ELF 哈希](arm-source-binary.sha256)

重建独立运行库时，将已应用 P1-003 注册补丁的 sherpa 源码复制到一个新目录。在副本应用 P1-004 补丁，以 P1-003 build manifest 中 `commands[2].argv` 的 CMake configure 参数为基准，将源码和输出目录指向新副本。保持源 SDK、ABI 和编译选项。完成 configure 后构建 `sherpa-onnx-c-api` target，选取生成的 `libsherpa-onnx-c-api.so`。运行库由新 sherpa 和哈希一致的 P1-003 ORT 共同组成。本次已保存实际构建日志。[CMake configure](sherpa-configure.log) · [库编译日志](sherpa-compile.log)

在 Windows 项目根目录使用既有 FLEURS 缓存和已交付的 ARM 二进制生成压缩包。下面是实测前的打包命令。下一次使用新输出目录。

```powershell
python scripts/build/prepare_p1_004_bundle.py --cache build/host/m3_source_bootstrap --runner build/host/p1_004_impl/p1_004_cpu_runner --sherpa build/host/p1_004_impl/build/runtime/libsherpa-onnx-c-api.so --output-dir build/host/p1_004_board_overlay
```

板端先把锁定的 P1-003 包复制到普通账号能读取的 RAM 目录。P1-004 压缩包可以用 SD 卡复制或用本次验证的串口脚本传输。UART 脚本要求板端已经登录，Windows 当前的串口终端须释放端口。压缩包解开后由 `bundle/run.sh` 校验两个包，接收 P1-003 目录、新结果目录、`baseline` 或 `profile`、重复次数四个参数。[打包入口](../../../scripts/build/prepare_p1_004_bundle.py) · [串口传输入口](../../../scripts/benchmark/p1_004_board_uart.ps1) · [板端执行入口](../../../scripts/benchmark/run_p1_004_board.sh) · [板上基线命令](baseline-command.txt)

执行平台使用双核 ARMv7 Linux。两档 intra-op 对照保持相同模型、语料顺序、语音样本与 CTC 配置。普通基线关闭 profiler，并在每档初始化后先完整预热一遍。实际 feature/decode 中的 ORT 节点另以 `0.wav` 采样，保留单独的原始 JSON trace。[ONNX Runtime 线程说明](https://onnxruntime.ai/docs/performance/tune-performance/threading.html) · [ONNX Runtime Profiling](https://onnxruntime.ai/docs/performance/tune-performance/profiling-tools.html)
