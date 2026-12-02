# V06-01 合同取证

[实现规格](../../../docs/spec/implementation/M5_M6_M7_MATRIX_JOB_V1.md) 与公共接口、M3/M5/M6/M7、ADR、需求追踪已同步。候选的数值身份见 [M3 profile](../../../configs/model_preparation/matrix_job_v1_candidate.json)。HOST 用独立脚本验证两 shape、非页对齐但 8 B 对齐的起点、4 KiB 分段、容量少一字节、地址回绕和重叠；42/140 是合并连续区间的参考分段数，实际调度命令数待测。

    python reports/P7-002/20261202-v06-01-contract/address_reference.py

Vivado 2025.2 工具链的下一入口（仓库根，输出用新目录）：

    vivado -mode batch -source scripts/build/probe_matrix_datamover.tcl -tclargs build/v06-mover-probe

本机 PATH 无 vivado，/opt 与 /workspace 未找到该工具或 DataMover XCI。探针脚本尚未在厂商工具执行；catalog 属性名、接受值及最终参数以真实生成结果为准。保存 catalog-properties.txt、generated-properties.txt、ip-status.txt、XCI、wrapper 和哈希，再对照 PG022 与双方向 shutdown 波形检查 IP 配置和外部写静止。若 halt 端口未启用、时钟、宽度、IBTT、DRE 或模式不符，先调整 IP 并重新生成。随后分配并交叉核对 UAPI/寄存器、BD/DT 身份与诊断计数；冻结前不得进入 V06-02。无需接触 Windows 归档，可在有 Vivado 的 Linux 或 Windows 执行。

RTL/SYNTH/ROUTE 未运行，BOARD/PERF BLOCKED。新增 profile 未绑定运行时，部署 hash 空。deferred_tests：真实 IP/互连核验、ARM32 目标模块、统一板验与全量回归。当前任务状态统一见开发计划。
