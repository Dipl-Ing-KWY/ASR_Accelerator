# Navigator 三段录音双序配对

同一个 Navigator Linux 启动，保持 16×16、BTT17 和 T5 镜像。Vivado 按 100 MHz 实现，同启动回读确认旧 overlay 下实际 FCLK0 为 50 MHz。各运行关闭 stream/projection trace，由运行时日志验证实际 ORT 线程数为 2。运行原图纯 CPU、T5、U2、U1 精确槽加 U2。每段先预热 CPU 和 T5 各一次，再依次运行正序 A 与反序 B。计时为回放开始至 final 输出。录音来自项目板上 PCM 及原始模型 0.wav、1.wav 转换。输入和物料 SHA 见 [重放身份](raw/replay-fixtures.json) 与 [命令](raw/prepare-command.txt)。

| 输入 | Decode | 纯 CPU | T5 | U2 | U1+U2 | U1+U2 相对 CPU，两轮 |
|---|---:|---:|---:|---:|---:|---:|
| 板上录音回放 19.115 s | 30 | 28.207 s | 29.300 s | 28.487 s | 28.820 s | +0.589 / +0.637 s |
| 0.wav，5.632 s | 9 | 8.939 s | 9.447 s | 9.326 s | 9.177 s | +0.231 / +0.245 s |
| 1.wav，5.205 s | 8 | 8.115 s | 8.427 s | 8.478 s | 8.303 s | +0.097 / +0.279 s |

各时间是两轮中位数，最右列是每轮配对差。24 个计时进程均正常结束。每段的 partial/final 文本、样本边界和 Decode 数逐条匹配 CPU。三路物理 IRQ 在所有 PL 计时运行中各增加 48×Decode，CPU 无投影作业。脚本最后卸载测试模块和 overlay。输入为回放，未经实麦与 HP0 并发测量。U1 精确槽加 U2 的六个配对都慢于原图纯 CPU，长录音单 U2 的用时低于该组合。两轮规模用于筛选候选，U8 净加速门未通过。

候选 U1 精确槽 b7f59a3，U2 06db1b7。无 trace U2 使用固定 adapter 重链接，ARM32 ELF SHA-256 342564740ab1ed091e3613b76d4470d0cc77b7656c894514a9fc6d91d0f155e9。首次配对使用的 U2 ELF 在 trace-off 下未锁定两线程，并在串口超时后中断，已从上表排除。U3/U4 完整组与更少 DDR 数据流尚未纳入此比较。

- [独立解析](raw/check_multi.py) · [逐运行数据](raw/paired-result.json)
- [板端完整原始回传](raw/u8-int8-multi-01.tgz)，SHA-256 9fd484b35ef56e69b573113c5293f6d9ca99a67a79a6dfae8aaa7325ef7efc47。
- [板端执行器](raw/run-multi.sh) · [传输复现](raw/run-multi.ps1) · [UART 阶段输出](raw/board-console.log)。
