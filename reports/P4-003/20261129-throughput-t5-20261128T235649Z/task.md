# T5 候选任务包与架构输入

关联 P4-003、P1-006、P7-002。计划 v1.0 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §10，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。T3 opt-in 串行/双缓冲对照和 RAM 映射退出证据位于同分支，上游交付 `7bb6136512ad5eab55f2d5e1f4cc0ed5b0467b57`。

## 待架构评审

先实现 W8 16×16 单 A panel cache。固定 work 表为每个 node 和 M panel 的首个 N tile 声明 FILL，后续连续 N tiles 声明 HIT。FILL 在同一 work 原来的 AXIS A 段写入 panel cache，仍计算首个 tile。HIT 的 AXIS 输入只携带 PARAM 和各片 B，A 由片号和缓存地址内部重放。保留原 8 B PARAM 和 TLAST/TKEEP 规则。命令随新 profile 的生成型固定表和 M6 local request 传入，M5 保留 DMA 独占及实际长度验证。单一所有者直到前一个 work 成功应答退休并清空旧 RAM 读请求。避免在首个 FILL 未完成前发布 cache 身份。

Key 候选为 `profile/model, node, job_generation, m0, m_valid, k_total, quantization_context`。世代由单次投影 job 唯一标记，明确禁止仅凭 work tag 或 TX 地址判断命中。若配置允许 A_signed 或 Za 的变化，两者参加 key。HIT 在第一个可观察副作用前核对 key 和命令。cache 空或不匹配时终止当前硬件 work，沿原恢复通路处理，HIT 包中无 A，不能隐式回退。FILL 进入即撤销旧 key，完整接收且正常退休后发布新 key。取消、reset、fault、job 结束均失效，尚未消费的 read 先排空或按世代丢弃。硬件命令字段编码、M6 job generation 来源和 cache BRAM/端口组织由架构评审冻结，主机判据不依赖该编码。

逻辑容量为 OUT 38 KiB，FFN3 10 KiB。满速读取需求为每 q 16 B。A 的内部组织须证明一拍给出 16 个独立 row bytes，AXIS 连续 64 位写入须给出明确转置与切片寻址方案，资源与布线留给实际 Vivado 报告。核评审明确 FILL 的写入与计算同时发生时，控制器如何限制读写于已写完 slice 与 bank 生命周期。

## 写入和退出

- M7 owner 修改 cache、reader 和与 T3 的接入，禁止与 T4 同时写这些文件。M3 owner 修改工作表和打包生成。集成 owner 冻结 M6 命令、profile 同源常量和布局 ID。
- 独立验证从 T0a 冻结 W8 packet 和 Golden 派生 HIT 字节、key、可重放 A 顺序及整 work 输出。命令错误、跨 node 或输入世代、M 和量化不匹配、未退休 FILL 即 HIT、fault/cancel/reset 后陈旧请求为独立负例。
- 首批 48 work，FILL 4、HIT 44，TX 目标 1,278,336 B，RX 49,152 B。相同完整 work 仿真在 100 MHz 对照 T3 周期，完整系统 M6 窗口与 Custom Op 另以 T0b 板测基线对照。
- 本稿仅供架构评审，公开接口或 RTL 的写入待合同冻结。
