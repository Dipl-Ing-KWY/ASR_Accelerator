# P6-001 领航者实板 CPU_ONLY 管道重放

COM3 上确认领航者运行 PetaLinux 内核 `6.12.40-xilinx-g31626ef92ff1`，由板上 ARMv7 双核原生执行。复用启动卡上经 SHA-256 核验的原模型、词表和运行库。将此前 QEMU Cortex-A9 验证的同一个 ARM32 程序与锁定波形上传到 `/tmp`，往返串口传输均核对 SHA-256。[板端检查](raw/preflight.log) · [软件与硬件接口检查](raw/preflight-extra.log) · [上传](raw/uart-upload.log) · [下载](raw/uart-download.log)

在写端保持打开时，送入 44,800 个样本后读到第 4 个非空 partial。再送入其余样本，关闭管道前读到第 6 个 partial。关闭后只输出一个 final，累计 87,382 个样本、9 次 Decode，转写与锁定基线逐字一致。主机独立检查了两份 EOF 前快照都是最终事件序列的前缀，样本索引和单调时间保持顺序。[执行日志](raw/board-run.log) · [第一阶段](raw/phase1.jsonl) · [关闭管道前](raw/phase2.jsonl) · [结果](raw/results.json)

当前启动配置未枚举音频采集设备或 ASR DMA 平台设备。P2-004 的真实有限录音仍需集成采集控制、时钟测量和 Audio SG，并接入实际 Linux 调度适配器。本轮验收范围为真实板端的锁定录音重放，物理 MIC、持续实时性和 HYBRID 待验。启动卡文件和 FPGA 配置未改动。[有限录音合同](../../../docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md) · [复跑与哈希](manifest.json)
