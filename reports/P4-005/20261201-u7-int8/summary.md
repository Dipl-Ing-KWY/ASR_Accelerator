# U7 带宽扩展入口

状态 DEFERRED。v2.0 要求 U4 及已选 U5/U6 候选集成后，再用真实 HP0 喂数与端到端 profile 判断是否扩展 AXI。已有 T5 100 MHz 账本确认输入节奏可掩盖 U5 节省的排空，但主机仿真没有 DDR/HP 仲裁与音频/CPU 并发测量。保持现有 64-bit AXIS 和 100 MHz。首次板级决策前冻结同 IP/BTT/DT/驱动、音频条件、有效 beat、停顿和完整作业时间。依据 U0b 并发测量，再评估独立数据时钟或多 HP 的实际余量。

BOARD/PERF 证据目前 BLOCKED（JTAG 目标 0，串口为空），此任务没有新 RTL、时钟或构建配置。
