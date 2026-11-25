# P3-004 领航者异步联合板测

2026-11-24 · XC7Z020 · ARM32 Linux `6.12.40-xilinx-g31626ef92ff1` · `m5-m6-async-board-v1` · **受控板测子项 PASS** · `deployable=false`

异步内核模块复用已验证的 M6、AXIS stub 和 Simple DMA 固件。ARM32 用户态验证程序访问独立测试设备，参数固定为合成 FULL/TAIL 包。内核通过 `W=1`、MODPOST，板上复跑了七个作业，核对 10 次 RX armed、8 次 M6 START、7 次 TX issue、14 份 DMA 成功回调和 7 份 PL 成功 IRQ。9 条结果、完整原始轨迹和最终引用账本通过后，脚本正常卸载模块并确认设备节点消失。[合同](../../../docs/spec/implementation/M5_P3_004_M6_ASYNC_BOARD.md) · [ARM 构建](raw/arm-build.log) · [最终实板日志](raw/ASYNC20261124FINAL-target.log)

| 场景 | 结果 |
|---|---|
| 正常及两次恢复首包 | 每次运行 FULL 16→8 B 和 TAIL 21→13 B。逐字节核对和聚合校验通过，保留独立 TX/RX cookie、M6 tag 和实际输出长度。 |
| 最后 FD 关闭 | RX 已 armed 时，关闭普通 observer 和非最后一个 dup 均保持 owner。关闭最后一个 dup 后真实 `.release` 触发取消，M6 START 和 TX issue 均未发生。双向停机、局部复位、guard 和资源释放通过。 |
| START 后显式取消 | 读回 M6 接受 START 后取消，TX 未发出。模块核对 ABORTED 和零字节计数，原始轨迹确认双通道 `HALTED` 和复位初态。重取通道后以新 epoch 和 tag 完成首包。 |
| 真实事件迟投递 | 原始日志证明 2 份 DMA 回调和 1 份 M6 IRQ 已实际发生。测试延迟投递这 3 份不可变事实，真实停止后只保留事件和作业引用。放行后记录 3 次晚事件，终态发布次数仍为 1。 |
| 受控 OFFLINE 监督 | 软件 gate 暂停恢复 worker。独立计时器先发布 OFFLINE，当时两个缓冲区共 192 B 仍受 pin 保护。放行后实际停机、复位、排空引用并释放内存。OFFLINE 保持，新 START 被拒绝。 |

目标 BusyBox 缺少 `timeout`，使用 POSIX 进程看门狗后完成七个作业。启动镜像的 `CONFIG_LOG_BUF_SHIFT=14`，事后 `dmesg` 覆盖了前半段记录，即使扩大读取窗口也只能得到后半段。最终版本在启动作业前从 `/dev/kmsg` 连续采集，检查起止记录之间序号连续，再执行原始寄存器和生命周期校验。两次修订均在验证脚本内完成。[最初的命令缺失](raw/ASYNC20261124C3-target.log) · [不完整快照的拒绝](raw/ASYNC20261124C4-target.log) · [kmsg 与停机检查](raw/ASYNC20261124C4-stop-proof-kmsg-preflight.log) · [在线采集复跑](raw/ASYNC20261124C5-target.log)

最终验收从干净启动加载完整包，使用冻结的同一测试程序和内核模块。正常卸载后重启确认临时 FPGA 状态、固件文件、DMA provider、设备树和测试节点均已清除，COM3 回到 PetaLinux shell。[固件加载](raw/ASYNC20261124FINAL-fixture.log) · [重启核对](raw/ASYNC20261124FINAL-clean.log)

## 复跑

在干净启动的领航者板卡上传并解包测试包。从解包目录执行以下命令，run ID 每次更换。[交付包](../../../artifacts/board/20261124-p3-004-navigator-m6-async/p3-004-m6-async.tgz) · [命令与哈希清单](manifest.json)

```sh
set -e
chmod 700 p3_004_m6_async_smoke
sh load_verified_fixture.sh
sh run_p3_004_m6_async_probe.sh ./asr_m6_async_probe.ko ./p3_004_m6_async_smoke \
    /lib/firmware/asr-p3004-m6-joint.bin \
    7c723f297795abe41db75a01a55db9a3420a387a510cecced33862a90d1b149f m6_async_replay_01 --run-async
```

本轮覆盖 RX armed 和 START 后的受控取消边界，以及真实回调的延迟投递。生产固定算子、在途 TX 或输出背压时关闭、真实 provider 永久阻塞、外部解绑和音频并发仍按后续任务验证。[开发计划](../../../docs/AGENT_DEVELOPMENT_PLAN.md#17-当前下一任务与排期方式)
