# P4-004 8×8 离线投影控制集成

本配置连接 [M6 控制](06_ACCELERATOR_CONTROL_IMPL.md)、[M7 输入](M7_8X8_PROJECTION_FEED.md)、[M7 结果输出](M7_8X8_RESULT_TX.md) 与现有 M8。`navigator_projection_core` 的 AXI-Lite 地址从本地零地址开始，输入和输出 AXIS 均为 64 位。接口同在 `clk_compute`。`rst_compute` 为高有效同步复位，由未来的系统顶层协调。本配置标记 `deployable=false`。

## 固定表与接单

`generate_projection_control_profile.py` 校验 P1-006 bundle，从两张 schedule 建立 192 条 work 记录。离线映射为 `BLOCK_ID=1`（out）和 `BLOCK_ID=2`（ffn3），沿用 M5 UAPI 的投影编号，`SHAPE_ID=1` 表示该 block 下的固定 shape，`WORK_ID` 使用 schedule 的索引。每条记录自同源生成输入/输出字节数和 `m0/n0/m_valid/n_valid/K`。选择或长度校验失败不发 `work_req`。运行时 PARAM 仅提供 Za。

本顶层启用 `REQUIRE_M7_READY_FOR_START`。真实 M7 的 ready 在健康空闲时独立于 valid，协调复位后才会从 STOP 回到可接单状态。M6 用 quiescent 判断中止已排空，用 ready 区分是否可重新接单。ABORTED 或 ERROR 经 W1C 清除后，若 M7 仍停机，START 返回 SLVERR，tag 和计数不变。正常 DONE 经 W1C 清除后可直接启动下一 work。既有合成探针保留通用 M6 ready/valid 行为。

## 计数与终态

- M6 计数器采集输入与输出 AXIS 握手及 TKEEP。M7 成功响应报告本次有效输入字节计数及输出打包器实际发出的字节数。M6 对照预期长度和独立物理计数。
- M7 输入/馈送故障、M8/响应衔接故障、结果存储/输出故障依次映射到 M6 已定义的输入、计算、输出类别。故障与成功响应走各自独立通道。
- 最终输出受背压时不发布 DONE。中止保留已经呈现的输出拍，等待握手或协调复位。正常成功响应被 M6 消费后，M7 释放工作，M6 等 quiescent 才发布 DONE。
- BUSY 时合法 ABORT 提交边沿直接抑制 TX 将新读响应发布为 AXIS beat。已经呈现的 beat 同拍仍可握手并计数。内部通道由 STOPPING 的持续 cancel 收敛，同拍已经观察到的错误优先于中止。

## 验证入口

`python scripts/verification/run_m7_projection_feed.py --joint-control --output-dir <新目录>`。该入口生成离线配置并记录规格、RTL、脚本、模型参考包和生成文件的 SHA-256。两个投影的真实工作对照 P1-006 Golden。验证包括 AXI-Lite START、连续工作、IRQ、物理计数、末拍背压、中止排空、W1C 后重启拒绝、协调复位后的首个工作、坏 TLAST 和不存在的 work。系统级 AXI DMA、PS/PL 时序和实板验证归入后续验收。
