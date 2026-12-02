# T6 固定 work 分组执行能力勘查与候选合同

计划 v1.0 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §11，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。实现基线 `f31900ec87253cde0116c096d45abaf54305257a`。关联 GitHub #3、#11。本稿为架构评审输入，profile 为 `deployable=false`。

## 当前能力

- BD 锁定计算 DMA 的 `c_include_sg=0`，16×16 时设置 17-bit BTT。驱动 DT 检查拒绝 `xlnx,include-sg`。提交调用 `dmaengine_prep_slave_single`，每 work 分别提交 TX/RX、等待回调/M6 和读回 RX_LEN。
- 现有 Linux HAL 批量入口与内部多 work 迭代不减少现有 DMA doorbell。音频 SG 是独立通道的证据，计算 DMA 与 64-bit TX/RX 多包链仍待验证。
- 17-bit 单次上限 `(1<<17)-1=131071` B，冻结 OUT 单 work `77832` B，两个为 `155664` B。分组要求多 BD，禁用将两个包拼成单一 Simple DMA 的设计。
- 主机本轮未运行 exact kernel provider 的 SG 同时提交、每 BD 包边界、按 BD 取 actual length 和 IRQ coalescing 能力测试。核对 build 脚本要求的 provider 源 SHA、实际内核配置和 Linux 生命周期，作为选定方案前置门。

## 候选合同

1. 先验证 2-work，同一固定 job/group identity，每个 work 保留一个 MM2S 包和一个 S2MM 包。固定顺序、期望长度、tag 与 group epoch 由同源 profile 编码。后续最多 4 work 需要同一验证矩阵。
2. M5 管两个 DMA channel 的 BD、屏障、缓存所有权、doorbell、回调和 stop。先提交整组 S2MM，确认已武装，再允许 M6 组开始及 MM2S。对 MM2S 每 work 边界证明 TLAST，S2MM 验证 TLAST/actual length 和 status 与 work 身份映射。
3. M6 在当前 work 成功退休后按固定表推进下一个本地 work，只控制 M7/M8。错误锁存第一个失败域和 work，停止发出后续 work。
4. 每组校验后写到 job 私有聚合。所有组成功并校验身份后才对调用方执行单一发布。任意组失败、超时或取消保留用户输出哨兵。
5. fault/cancel/timeout 后阻止新提交并隔离 DMA，确认 `terminate_sync`、M6/M7/M8 quiescent 和旧 IRQ/callback 隔离后再回收；旧 epoch 完成不能计入新 job。
6. 分别观测每 work 逻辑 BD、两路物理 DMA IRQ、M6 IRQ 和 START，以及 M5 doorbell 和端到端墙钟。任何合并收益取自实际计数而非 ABI 调用次数。

实现 owner 为 M5、M6，集成 owner 维护 BD、DT、profile 和 UAPI。独立审查包含错长度、预取消、在途取消、组中部和尾部失败、迟到旧 IRQ、同 fd 恢复重试、所有失败出口输出哨兵。当前 HOST 仅完成源码能力勘查与 BTT 账本。RTL/SYNTH/ROUTE/BOARD/PERF 均未运行。


主机 Python oracle 在冻结 24-work 每节点账本上通过分组大小 2、3、4，覆盖首组、中组、尾组失败、旧 epoch 回调及预取消，并验证输出哨兵没有改变和重试。账本保留逻辑 BD 数，物理中断和 doorbell 留 NOT_MEASURED。[分组执行](raw/group-oracle-execution.json) · [原始账本](raw/group-oracle.json)


主归属为 P7-002。最初命令日志保留执行时的 P4-003 归档目录，复跑脚本见本目录 raw。
