# P7-002 T5 M5 缓冲初始化和日志开销优化

T5 冻结合同沿用 20590b2 §5。源码基准为 35f8173，消除重复初始化为 edf5238，候选板测源码为 558b845。使用已通过布线的 T5 R2 镜像，固定 Navigator XC7Z020、100 MHz、17-bit Simple DMA 及 W8 16×16 的 OUT、FFN3 各 24 work。

## 修改

- TX 输入拷贝覆盖全部提交字节。改为先初始化 TX 前后保护区，再拷贝有效输入，避免每双投影额外写入 1,278,336 B。缩短包仍覆盖前一个较长 work 遗留的尾部。保留完整 TX/RX 守卫和数值校验。
- 正常 ioctl 的 JOB_GEN 和 TABLE 明细使用现有 debug 级别，保留运行摘要和错误日志。诊断模块继续打印明细，第二项修改前后的诊断模块 SHA-256 完全一致。
- Xilinx 固定 provider 的 IRQ 可启动已挂入 pending 队列的描述符。提前挂入会改变冻结行为和异常清理。本轮沿用 S2MM arm → M6 START → MM2S prepare/submit/issue，保留 active tag、状态读回和错误停机路径。RTL、bitstream 与 UAPI 保持原基准。

## 实测

诊断 A/B 在同一镜像上各运行两个投影，四组交叉顺序，另保留未计入的 00 warmup。48 work 的 CASE begin 到 START 均值由 222.587 降至 212.174 µs/work（4.68%）。START 到 TX_ISSUE 及完整诊断投影未见同方向收益。逐 work 的 FILL/HIT、实际 DMA 长度、三方完成、保护区、INT32 Golden、JOB_GEN 与恢复均通过。[独立诊断复核](../20261129-m5-dma-submit-opt/summary.md) · [原始诊断证据](raw/t5-m5-tx-01.tgz)

正常 ARM32 ioctl 试验使用同一个静态核验客户端和冻结预打包输入，核对每个 work 的 tile-major INT32 输出。每次投影前提交少一字节的负例，均得到 EMSGSIZE，输出哨兵与完成身份保持原值。下表为计时区间包括 OUT 和 FFN3 的两次 ioctl 之和，四组交叉顺序取中位数，排除每个模式的 00 warmup。

| 控制台和优化因素 | 原版 | 候选 | 耗时降幅 |
| --- | ---: | ---: | ---: |
| printk=4，仅去掉重复 TX 初始化 | 38.446 ms | 34.393 ms | 10.5% |
| printk=4，去掉重复初始化并降低明细日志级别 | 37.660 ms | 32.051 ms | 14.9% |
| printk=7，两项优化，串口可见 info 日志 | 786.314 ms | 127.361 ms | 83.8% |

printk=7 的下降主要反映当前串口输出成本。printk=4 的组合候选中，内核 copy_and_aggregate 双投影中位数由 4.040 ms 降至 3.128 ms，M6 硬件合计中位数约 2.154 ms。原版在相同口径下也小于 3.0 ms，M6 窗口达标属于正常执行器测量范围差异。完整 Custom Op 和流式 ASR 仍待 HAL 变长包接入后测量。

第三轮 quiet 实验的末尾 dmesg 快照只保留 7 个计时行，保留归档；第四轮改为每次 ioctl 后按 job_id 立即收集并核对内核计时和完成行。表中 quiet 组合数据使用第四轮。第五轮同法测量 guard 单因素。全程同一个 Linux boot UUID，恢复后 joint/mic overlay 和 console loglevel 7 已核对。[末次板卡恢复](raw/postflight.log)

## 复现和证据

- ARM32 两版内核模块通过固定 PetaLinux 树的 W=1 构建。[guard 构建日志](raw/guard-kbuild.log) · [候选构建日志](raw/final-kbuild.log) · [候选构建身份](raw/final-build-identity.json)
- 执行器使用同一 [ARM 核验程序源码](raw/t5-exec-check.c)，以冻结的 ps/include/asr_projection_exec_uapi.h 和 build/t5-full-replay-r3 中的生成头文件编译。[编译输出](raw/exec-build.log)
- 正常 ioctl 原始归档 [01 guard ambient](raw/t5-m5-exec-01.tgz)、[02 组合 ambient](raw/t5-m5-exec-02.tgz)、[03 quiet 初测](raw/t5-m5-exec-03.tgz)、[04 组合 quiet](raw/t5-m5-exec-04.tgz)、[05 guard quiet](raw/t5-m5-exec-05.tgz)。02 轮缺失的早期 M5_TIMING 由同时采集的完整串口日志按 job_id 补齐。[02 串口完整记录](raw/exec-campaign-02.log)
- [诊断 runner](raw/run-board-pair.sh) · [正常 ioctl runner](raw/run-exec-pair-capture.sh) · [命令记录](raw/commands.md)
