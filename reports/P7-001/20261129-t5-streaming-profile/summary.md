# P7-001 T5 Navigator 板上流式转录 Profile

T5 HAL 和两节点 Custom Op 在实际 Navigator 上完成流式转录。正式对照使用 CPU_ONLY、T3 16×16 overlap、T5 16×16 A panel cache。两套 HYBRID 从同一提交 7cdb15d 编译 runtime 和 HAL，使用同一份改图，分别选择冻结的工作表。两套内核模块使用同一份 558b845 驱动源码与固定 PetaLinux 内核，生成头与 bitstream 对应各自 profile。输入适配器同一二进制，设备为 XC7Z020 ARMv7，ORT 双线程，加速域 100 MHz、Simple DMA BTT17。

## 功能结果

- 三种模式重放同一份 19.114667 秒实麦 PCM，224 个输入 period，输出端共 305,835 样本。30 次 Decode 的每条 partial、唯一 final、chunk 和样本边界逐条一致。
- OUT 和 FFN3 每个 Decode 各有一次 PL 作业。T3、T5 各 60 个完成作业与 1,440 个 work，MM2S、S2MM、M6 三路物理 IRQ 各增加 1,440。CPU_ONLY 无 PL 作业。T5 每作业 HAL 记录的 TX/RX 长度与冻结表一致，内核在推进 work 前核对三方完成、实际输入输出长度和完整保护区。
- T5 HAL 按 FILL/HIT 表打包变长 TX，按冻结顺序将连续缓冲直接交给同步 ioctl。RX 维持 tile-major，由原 HAL 路径组装。两种 HYBRID 一整段的 DMA TX 分别是 70,790,400 B 和 38,350,080 B，少传 45.8%。段级和逐 work 独立固定数据判据沿用 T5 原算术与诊断检查。
- 两轮结束均恢复原 joint FPGA、音频和投影 overlay，板上的测试模块已卸载，原控制台日志级别已恢复。OF overlay 释放时出现已有的 #10 警告。[恢复日志](raw/postflight.log)

## 实测 Profile

以下取同源码配对 02。01 轮使用历史 T3 模块和先前 runtime，用于链路核验。

| 流式指标 | CPU_ONLY | T3 16×16 | T5 16×16 |
| --- | ---: | ---: | ---: |
| 首条非空结果 | 1.807 s | 1.921 s | 1.886 s |
| 名义输入结束到 final | 8.560 s | 10.829 s | 9.738 s |
| 回放开始到 final | 27.675 s | 29.943 s | 28.853 s |
| 30 次 Decode 累计 | 26.095 s | 28.304 s | 27.234 s |
| 输入结束时尚未发布到结果的样本 | 95,579 | 116,059 | 107,867 |

| 两节点累积阶段 | T3 16×16 | T5 16×16 |
| --- | ---: | ---: |
| OUT 完整 Custom Op | 1.744 s | 0.952 s |
| FFN3 完整 Custom Op | 0.500 s | 0.301 s |
| 两节点完整 Custom Op | 2.244 s | 1.253 s |
| HAL 提交前 TX gather 或连续性检查 | 395.761 ms | 0.191 ms |
| M5 内核 ioctl | 1.194 s | 0.893 s |
| M5 完整守卫和缓冲比较 | 539.906 ms | 464.901 ms |
| M6 硬件周期按 100 MHz 折算 | 104.754 ms | 64.152 ms |

T5 两节点完整 Custom Op 减少 44.15%，其中 OUT 减少 45.41%，FFN3 减少 39.74%。尾部积压较 T3 少 1.091 s，Decode 累计少 1.070 s。CPU_ONLY 在此录音上仍有最快的首条及 final。首条和 final 的计时基准为 paced replay 开始，模型初始化单独统计。各层计时相互嵌套，不能相加。这里是同一个固定录音的一轮同源码配对。多语料统计、原生麦克风同时采集和 T5 链接版本的 OFFLINE_FIXED codec 不在此次验收范围，当前 T5 候选用于 HYBRID。

## 证据与复现

- [同源码 02 独立检查及逐阶段数据](raw/paired-profile-02.json) · [02 原始回传包](raw/t5-stream-profile-02.tgz) · [02 板端物料哈希](raw/board-kit-t5-stream-profile-02.sha256)。
- [01 首轮原始回传包](raw/t5-stream-profile-01.tgz) · [01 核对数据](raw/paired-profile-01.json)。
- [T3 同源码 ARM32 构建](raw/t3-matched-arm-build.log) · [T5 ARM32 构建](raw/t5-arm-build.log) · [T3 同源码驱动构建](raw/t3-matched-kbuild.log) · [HAL 表重复生成哈希](raw/generated-tables.json)。
- [板端 runner](raw/run-stream-profile.sh) · [串口打包、运行与证据回传](raw/board-campaign.ps1) · [输入预置检查](raw/prestage-board.log)。在板上验证原模型 SHA 后，以 [delta](raw/model-delta.log) 重建完全相同的两节点改图，并使用原 PCM 归档解压。原输入和模型哈希也随每轮原始包回传。
- [具体执行命令](raw/commands.md) · [48 项板测证据 checker 回归](raw/host-board-tests.log)。
- [独立 HAL 字节级验证](raw/hal-independent/check-result.json) 对照固定 P1-006 独立 oracle，48 个 work 的直接打包和模板打包均逐字节通过。[单字节变异拒绝](raw/hal-independent/negative-check.log) · [代码和板测证据绑定](raw/verification-snapshot.json)。
