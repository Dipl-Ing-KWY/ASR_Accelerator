# Navigator 16×16 GEMM 节点替换和上板验证候选

候选为 `deployable=false`。实板以 [8×8 回放验收](M5_P4_005_NAVIGATOR_PROJECTION_REPLAY.md) 为前置，先完成所选 8×8 版本的板上验证并保留基准证据，再切换 16×16。16×16 回放检查 DMA、M6 和 GEMM 的数值及恢复行为。整图 Linux 驱动接入与性能测试另有验收入口。[实板记录](../../../reports/P4-006/20261126-board-campaign/summary.md)

## 候选接口

- 固定模型为 P1-005 使用的 Zipformer Small CTC INT8。只替换 `/out/MatMul_quant` 和 `/feed_forward3/out_proj/MatMul_quant`，依次使用 `projection_id=1,2`、`shape_id=1`。输入、输出、权重边保持原图连接。Host ORT 使用候选专属生成表，其他节点继续由 ORT 执行。
- 两节点均为 `M=32,N=192`，OUT 的 `K=2432`，FFN3 的 `K=640`（以候选物料的 `schedule.json` 为可执行来源）。阵列边长 16，K slice 为 64，每个 M tile 内按 N 递增，每节点共 24 个 work。累加采用 `int32`，数学口径为 `(uint8(A)-za) × int8(B)`，`zb=0`。
- 每个 DMA 输入包含一个 8 字节 PARAM beat（低字节为 `za`）与逐 K slice 的 A、B。A 为 16×64 row-major，B 为 64×16 K-major，每块为 1,024 字节。AXIS 宽度 64 bit。每个 work 的结果为 1,024 字节，按 tile row-major、little-endian INT32 排列。
- OUT 的 MM2S 长度为 77,832 字节，FFN3 为 20,488 字节。Simple DMA 采用 17 位 BTT、32 位地址、64 位数据、无 DRE，DDR 数据路径使用 HP0，寄存器控制使用 GP0。DMA IP、设备树 `xlnx,sg-length-width` 与驱动均须一致。S2MM 回放缓冲的提交长度为 1,056 字节，完成长度须为 1,024 字节，额外 32 字节用于守卫检查。
- 选择候选 FPGA 身份 `0xf6001000`，M6 BUILD/CONFIG 为 `0xf6000010` / `0xf6000310`。回放固件使用 `asr/navigator_16x16_projection_replay_v1.bin`。M5 持有通道并检查身份，先提交 S2MM，再通过 M6 START 启动作业，然后提交 MM2S。三路完成、长度、Golden、守卫字节及超时复位均须通过。

## 验收顺序

1. 离线生成 16×16 专用改图、M6 ROM 和 PS 路由表。用原始 ONNX 权重和实录激活做直接 INT64 对照，并核对 48 个 work 的输入布局和输出聚合。Host ORT 对比原图全部输出并检查实际 TX 选择，拒绝错误权重、越界 ID 和缺失 ID。
2. 在联合 M6/M7/M8 RTL 对代表性 work 验证输入和输出长度、位置、Golden 以及 AXIS 背压。使用 XC7Z020 系统实现报告核对 100 MHz FCLK0 的 setup、hold、路由和资源。
3. 等所选 8×8 版本板上验收完成，记录同一板卡、电源和系统镜像的基准包及原始证据。切换至成套的 16×16 bitstream、设备树、模块和固件，再跑两个 work 0、一次 FFN3 无 TX 的超时复位和一次重试。验收需要长度、三路完成、Golden、守卫及恢复的独立日志检查全部通过。
4. 在同一套 16×16 联合 DMA/M6/M7/M8 回放镜像上，使用独立全量诊断模块分别运行 OUT 与 FFN3 的 24 个 work。独立复核 work 顺序、长度、Golden、聚合 SHA-256 和停机回收。随后把 16×16 表接入候选 Linux 在线运行时，用同一 PCM、chunk、模型版本和 ORT 线程配置比较 CPU_ONLY、8×8 与 16×16。固定节点范围与计时口径，记录端到端、两节点执行、DMA/计算时间以及结果一致性。

M7/M8 实现依据 [16×16 阵列规格](M8_16X16_ARRAY_CANDIDATE.md)。复用 [P4-005 的 DMA/回放协议](M5_P4_005_NAVIGATOR_PROJECTION_REPLAY.md) 与证据采集方式。

## 复现入口

1. 使用项目已有的 ONNX/ORT Python 环境运行 [候选生成器](../../../scripts/model_preparation/prepare_navigator_16x16.py)；`--source-candidate` 指向带同一冻结模型及首 chunk 输入的 173 节点离线候选目录。分别运行 [独立回放](../../../scripts/verification/run_navigator_16x16_replay.py) 和 [ORT/Host HAL 对照](../../../scripts/verification/run_third_projection_graph.py) 的 `--batch` 模式。
2. 使用 [板级配置生成器](../../../scripts/model_preparation/generate_navigator_m6_joint_config.py) 的 `--projection-replay-16x16` 模式。[系统构建](../../../scripts/build/build_navigator_m6_joint_probe.tcl) 绑定候选的 `control/m6_control_params_pkg.sv`、`generated/p1006_reference_constants.sv` 和生成的板级 Tcl。用 `dtc -@` 编译生成的 DTS overlay。
3. 将独立软件回放结果传给 [向量生成器](../../../scripts/model_preparation/generate_projection_replay_vectors.py) 的 `--array16-validation`，再用 [模块构建入口](../../../scripts/build/build_p4_005_projection_replay.sh) 绑定目标内核、M6 头文件、板级头文件和向量。[核验打包](../../../scripts/build/package_navigator_projection_replay.py) 使用 `--array-side 16`。

完成 8×8 板测后，从 16×16 核验包根目录先检查 `sha256sum -c SHA256SUMS`，再按 P4-005 的 FPGA Manager 和 overlay 流程切换至本包固件与设备树。记录切换及实际加载状态，再执行以下命令。

```sh
. ./replay.env
sh ./run_p4_005_projection_replay.sh ./asr_projection_replay.ko \
  /lib/firmware/asr/asr-navigator-16x16-projection.bin "$FPGA_SHA256" \
  /lib/firmware/asr/navigator_16x16_projection_replay_v1.bin "$VECTORS_SHA256" \
  "$SOURCE_MANIFEST_SHA256" "$VALIDATION_SHA256" ARRAY16RUN01 --run-projection
```

全量诊断使用 [向量生成器](../../../scripts/model_preparation/generate_projection_full_replay_vectors.py) 的 `--array16 --candidate-dir <candidate> --validation <software_result.json>` 模式，产物中的固件名为 `asr/navigator_16x16_projection_full_replay_v1.bin`。用 [ARM32 构建脚本](../../../scripts/build/build_p4_005_projection_full_replay.sh) 绑定目标内核、17 位 BTT 的板级头和候选 M6 表。按配套固件与 overlay 启动后，将模块与 [板端运行器](../../../tests/dma/board/run_p6_002_full_projection.sh) 放在同一目录，显式设置 `ASR_FULL_REPLAY_ARRAY_SIDE=16`，分别以 `out` 和 `ffn3` 参数执行。回传两份 `terminal.log` 后，使用 [宿主检查器](../../../tests/dma/board/check_p6_002_full_projection.py) 的 `--array-side 16 --bundle <candidate>` 选项复核。

## sherpa-onnx 流式接入

CPU_ONLY 读取原始模型。两个 HYBRID 分支共享已有双投影 Custom Op 改图，沿用相同的 projection ID、shape 和权重。每个 ARM32 可执行文件编入对应阵列的 M3 表。M5 编译期绑定同源 M6、板级配置与 work 表，启动时检查 FPGA/M6 身份和 DMA 配置。

`ASR_PROJECTION_EXEC_RUN` 沿用原命令号、请求结构和 24,576 B RX 容量。RX 依 work 顺序存放原始 INT32 tile，8×8 为 96×256 B，16×16 为 24×1,024 B。HAL 按 M3 表重排为 32×192 行优先输出。16×16 的两种投影总 TX 分别为 1,867,968 B 和 491,712 B。M5 在分配输入快照和提交 DMA 前按当前 projection 与阵列配置核对总 TX。使用旧 8×8 专用数值工具时，仍需配套 8×8 驱动。

从冻结候选 `build/tests/navigator-16x16-candidate` 中读取原始 manifest 和 `p1/p2` schedule，使用 [HAL 表生成器](../../../scripts/model_preparation/generate_hal_projection_tables.py) 的 `--navigator-16x16` 生成 `hal_projection_tables.inc`。原始 manifest 包含其生成路径，生成器锁定其字节与两份 schedule 的 SHA-256。通过 [运行时构建](../../../scripts/build/build_p6_002_navigator_runtime.ps1) 的 `-HalTable` 传给 16×16 可执行文件。通过 [在线驱动构建](../../../scripts/build/build_p6_002_projection_exec.sh) 分别绑定两套 profile。板端用 [配对运行器](../../../tests/dma/board/run_p4_006_streaming_pair.sh) 固定输入、线程和计时口径，宿主用 [证据检查器](../../../tests/dma/board/check_p4_006_streaming_pair.py) 比对每个 partial、final、HAL/M5 作业和物理 IRQ。

领航者双线程配对回放通过，两个 HYBRID 与 CPU_ONLY 的 partial、final 和样本边界一致。16×16 有 60 个真实作业和每路 1,440 次物理 IRQ，正常排空和卸载通过。延迟、尾部积压及分段计时见 [Issue #9 配对板测](../../../reports/P4-006/20261126-issue9-streaming/summary.md)。
