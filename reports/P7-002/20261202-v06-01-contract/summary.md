# V06-01 合同取证

[实现规格](../../../docs/spec/implementation/M5_M6_M7_MATRIX_JOB_V1.md) 与公共接口、M3/M5/M6/M7、ADR、需求追踪已同步。候选的数值身份见 [M3 profile](../../../configs/model_preparation/matrix_job_v1_candidate.json)。HOST 用独立脚本验证两 shape、非页对齐但 8 B 对齐的起点、4 KiB 分段、容量少一字节、地址回绕和重叠；42/140 是合并连续区间的参考分段数，实际调度命令数待测。

    python reports/P7-002/20261202-v06-01-contract/address_reference.py

Vivado 2025.2 工具链的下一入口（仓库根，输出用新目录）：

    vivado -mode batch -source scripts/build/probe_matrix_datamover.tcl -tclargs build/v06-mover-probe

Windows 协调方在隔离的 75e7c64 副本中校验原探针后执行，Vivado 2025.2 build 6299465 返回 0。AXI DataMover 5.1 Rev.37 状态 Up-to-date。已生成 XCI、实例模板、综合和仿真输出产品。manifest 记录协调方提供的四个文件摘要及参数摘录；云端未收到原始产物。CONFIG 两方向 Full、地址32、总线及流64、BTT23、burst16、无 DRE、同步 CMD/STS；模板 CMD72、STS8，时钟和复位可见，筛选未见 halt。以上仅签收该实例的配置。

下一入口：用生成工程的副本运行 scripts/verification/probe_matrix_drain.tcl，以 xpr、veo 为两个参数。实际 IP 接收单条 8 B S2MM 命令、单数据拍，禁止新提交，把 B 响应推迟 32 周期。检查地址、数据、字节使能及长度，B 握手前不能出现有效成功状态；核对 tag、唯一退休及其后 32 周期无额外写。HOST 仅用 Tcl 生成 SV 并用 Icarus + 端口占位模块静态展开成功。实际 XSim 待跑。此项即使通过也仅覆盖正向有限排空，故障丢失流/响应、MM2S、整条互连及 IRQ 退役须另取证。停写未证，映射继续隔离。

RTL/SYNTH/ROUTE 未运行，BOARD/PERF BLOCKED。部署 hash 空。当前任务状态统一见开发计划。
