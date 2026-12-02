# T0a 主机基线与任务放行

日期 2026-11-29 Europe/Berlin，UTC 运行标识 `20261128T235649Z`。计划 v1.0 固定为 main `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`，计划 blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。实现从 `f31900ec87253cde0116c096d45abaf54305257a` 分岔，未合并 main。版本、源码、规格、模型、输入及 Golden 的内容校验互相独立。[身份](raw/identity.json) · [冻结计划副本](raw/plan-v1.0.md) · [输入与周期/字节账本](raw/ledger.json) · [命令](raw/commands.json)

## 独立判据

从原 ONNX 抽取两个节点的 B 权重，从冻结激活取 A 和 Za。INT64 矩阵乘得到整数参考。依据布局逐片构造 PARAM64、行优先 A、K 优先 B 及行优先小端 INT32 结果。48 个 W8 工作的 DMA 有效包与结果字节逐项匹配，slot 填充单独核对，未计入 TX。未调用产品 packer，RTL 输出未用作参考。W4 依据冻结 FP64 量化次序独立生成全矩阵 Golden，四样本向量文件与冻结数据逐字节一致。诊断发现若改用纯有理数处理数学平局，OUT/FFN3 分别有 260/65 个量化值变化，现有 W4 参考保留 FP64 语义，变动不计入 RTL 误差。[独立运行](raw/oracle.log) · [平局诊断](raw/rational-rounding-diagnostic.log)

## 周期与字节

| 范围 | works | K 向量 | 有效 MAC | TX 字节 | RX 字节 | 周期来源 |
|---|---:|---:|---:|---:|---:|---|
| W8 16×16 完整两投影 | 48 | 73,728 | 18,874,368 | 2,359,680 | 49,152 | 封存板端约 456,700 拍，历史 M6 窗口 |
| W4 16×32 两投影紧凑候选 | 24 | 36,864 | 18,874,368 | 1,179,840 | 49,152 | 布局推导 |
| W4 16×32 两投影字节展开模型 | 24 | 36,864 | 18,874,368 | 1,769,664 | 49,152 | 布局推导 |
| W4 16×32 独立核四样本 | 4 | 6,144 | 3,145,728 | 不适用 | 不适用 | f319 仿真 9,151 拍，含 2,048 个结果 |

W8 的 PARAM/A/B 为 384 / 1,179,648 / 1,179,648 B。64 位输入理想下界为 294,960 拍，输出为 6,144 beat。W4 四样本的 6,144 个向量和 2,048 个标量结果之外尚有 959 拍，不以差值给该段分配未经观测的事件。

归一化初始状态：每个有效边沿从 pre 状态记录输入 `fire=valid&&ready`，累计 TKEEP popcount，停顿稳定检查独立。PARAM/A/B 由 work、当前片和段物理索引确定，取消后的 AXIS 握手计作 drop，不计入有效载荷。MAC 只统计合法握手，提交按固定 D 记账，fault/cancel 优先并清未提交；跨片连续，结果仅在最终提交后按行列顺序消费。片响应最早在非末片排空或末结果消费后；背压期间保持 payload。输出 beat、work 正常退休和错误终止单列。按每拍一个互斥阶段分类周期，同时单列装载与 MAC 重叠、上下游空转和停顿。未实现 cache 的基线使用 N/A；未来 cache 装载/命中/失效分别计数。软件构包、复制、提交、等待、组装分别取单调时间边界；三路物理 IRQ 分列，M6 窗口和软件等待重叠，禁止叠加为墙钟。未采集的事件保留 NOT_RUN。

## 能力与门

- 主机独立验证 PASS。Python 3.11.5、NumPy 1.26.4、ONNX 1.20.1。Icarus 12.0 默认 M8 的 13 组回归 PASS。完整 T1/T3 面向指定快照的 RTL 门各自执行。
- Vivado 2025.2 可识别，本轮工具探针的版本命令退出 1，安装存在与实际综合许可分别验证。T0a SYNTH/ROUTE 为 NOT_RUN。T1 单独尝试 160 MHz 同约束 OOC。
- Windows 枚举 UART/JTAG USB 转换器，未确认板上部署匹配或取得唯一板测占用。T0b BOARD/PERF 为 NOT_RUN，未宣称任何新板测收益。
- W4 QUALITY 为 BLOCKED，冻结语料、转录规范与可接受 CER 退化仍为 TBD。只放行整数 RTL。
- T0a 开工门 PASS，T1、T3 主机工作放行。T0b 与板级收益仍单列。[工具矩阵](raw/tool-probes.txt) · [Vivado 探针](raw/vivado-version.log) · [默认 M8](raw/m8-default-manifest.json)


归一化账本 checker 已通过含 AXIS stall、装载与 MAC 重叠及 drop-only 的正向样例。篡改 stall 中 payload 的反例以退出码 1 拒绝。[正向结果](raw/checker-output.json) · [反例](raw/checker-bad-stall.log)


四个 W4 冻结样本的 f319 RTL 回放通过，稳态总计 9,151 拍。 [命令](raw/w4-replay-command.json) · [日志](raw/w4-replay.log)
