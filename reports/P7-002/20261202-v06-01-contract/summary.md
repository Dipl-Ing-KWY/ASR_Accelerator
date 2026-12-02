# V06-01 合同取证

[实现规格](../../../docs/spec/implementation/M5_M6_M7_MATRIX_JOB_V1.md) 与公共接口、M3/M5/M6/M7、ADR、需求追踪已同步。候选的数值身份见 [M3 profile](../../../configs/model_preparation/matrix_job_v1_candidate.json)。HOST 用独立脚本验证两 shape、非页对齐但 8 B 对齐的起点、4 KiB 分段、容量少一字节、地址回绕和重叠；42/140 是合并连续区间的参考分段数，实际调度命令数待测。

    python reports/P7-002/20261202-v06-01-contract/address_reference.py

Vivado 2025.2 工具链的下一入口（仓库根，输出用新目录）：

    vivado -mode batch -source scripts/build/probe_matrix_datamover.tcl -tclargs build/v06-mover-probe

Windows 协调方在隔离的 75e7c64 副本中校验原探针后执行，Vivado 2025.2 build 6299465 返回 0。AXI DataMover 5.1 Rev.37 状态 Up-to-date。已生成 XCI、实例模板、综合和仿真输出产品。manifest 记录协调方提供的四个文件摘要及参数摘录；云端未收到原始产物。CONFIG 两方向 Full、地址32、总线及流64、BTT23、burst16、无 DRE、同步 CMD/STS；模板 CMD72、STS8，时钟和复位可见，筛选未见 halt。以上仅签收该实例的配置。

S2MM 复跑：用生成工程的副本运行 scripts/verification/probe_matrix_drain.tcl，以 xpr、veo 为两个参数。实际 IP 接收单条 8 B S2MM 命令、单数据拍，禁止新提交，把 B 响应推迟 32 周期。检查地址、数据、字节使能及长度，B 握手前不能出现有效成功状态；核对 tag、唯一退休及其后 32 周期无额外写。HOST 仅用 Tcl 生成 SV 并用 Icarus + 端口占位模块静态展开成功。Windows 协调方已在同一 VEO 对应的实际 IP 编译、展开并仿真成功，exit 0，1230 ns，passed=1，单独观察到 S2MM_DELAYED_B_DRAIN_OBSERVED。此项仅覆盖正向有限排空，故障丢失流/响应、MM2S、整条互连及 IRQ 退役须另取证。停写未证，映射继续隔离。

RTL 仅上述单写定向有实际 IP 仿真证据，SYNTH/ROUTE 未运行，BOARD/PERF BLOCKED。部署 hash 空。当前任务状态统一见开发计划。

下一组：probe_matrix_read.tcl（同目录、同一 XPR/VEO 参数）。第一笔 MM2S 检查 AR、延迟 R、单拍流与 tag5 状态；第二笔 tag6 在 AR 接受后停止发命令、拒供 R 64 拍，记录仍有 outstanding 的事实。仅 HOST Tcl 展开及占位模块静态编译通过，真实 XSim 待跑。两个 marker 与 passed=1 均须出现。隔离策略、IRQ 验证边界见实现规格。

### 上层所有者 HOST mock

复跑：`python -B tests/dma/mock/check_matrix_lease.py`。独立定向脚本逐事件对照预期 START、隔离、发布和释放副作用，并核对最终 lease 与 OFFLINE；轨迹见 lease-traces.log。正常用例覆盖过早 IRQ、旧 generation、重复 handler 和下一代中的陈旧 IRQ。扣 R、扣 B 两例分别在超时后送来迟到响应与重复 IRQ，原 lease 保持，发布/回收/新 START 均为零。三条轨迹匹配。模型采用单槽、每方向一个响应、显式 handler 进入/退出和同步事件调度。生产 RTL、Linux IRQ 并发、DMA 映射及实板仍待联合验证；本轮未接收新的 MM2S 实际 IP 结果。

最终裁决：Windows MM2S 两个 marker 依次出现，1400 ns，passed=1，exit 0；输入探针和完整日志摘要见 manifest。停止发 CMD 后 R 仍可在途。与 S2MM、HOST lease mock 合并，首版采用不可恢复的 OFFLINE/quarantine，冻结接口用于离线实现。无生产回收、物理 IRQ 或板测签收。
