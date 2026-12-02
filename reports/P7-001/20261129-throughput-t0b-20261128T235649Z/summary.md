# T0b 实板能力探测

T0a 已放行。2026-11-29 Europe/Berlin 的只读 Vivado Hardware Manager 探测发现一个本机 Digilent cable，打开目标时返回 Labtools 27-2269，未枚举 FPGA。未更改电源、JTAG 配置、SD、驱动或系统镜像。

- BOARD BLOCKED，未能确认连接目标及部署身份。
- PERF NOT_RUN，当前无匹配 PCM、CPU/W8 新板上配对。历史板测报告继续单列。
- T1/T3 主机与 Vivado OOC 仍可执行。[原始探测](raw/jtag-probe.log)
