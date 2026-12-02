# U5 完整 K 单因素候选

以本目录合同和 T5 53c3208 实现为基线。新选项默认关闭。M7 仍按原 K64 填充两个 bank，M8 用完整 K 一次请求和全局 MAC 序号计算。中间 bank 由向量末握手和 reader drained 决定回收，只有最后有效 K 后排空。保持 16×16、INT8、100 MHz 和原外部 RX/TX/TLAST。

- K=1、63、64、65、4096 定向仿真与独立 INT64 一致。含 3×5 尾 tile、背压、取消以及复位后再提交。每例 MAC 序号连续、每 work 排空一次 30 拍。换 bank 允许预取气泡。
- 真实两投影 + U0a 参考数据，steady/stress 各 48 work 和全部 12,288 INT32 正确。有效 MAC 18,874,368，TX/RX 仍为 1,278,336/49,152 B。排空 34,560→1,440 拍。
- 同一 T5 线上布局下，两种 M6 窗口均未缩短，分别仍为 195,696/244,703 拍。减少的排空在该装载节奏下转为供数等待。下一阶段需在 U4 片上复用候选重测。暂不合入生产，deployable=false。

命令：Icarus iverilog -g2012 -s tb_u5_work，输入 T5 生成常量、pl/rtl/dataflow 与 pl/rtl/compute 源、raw/tb_u5_work.sv，然后 vvp。联合 XSim 沿用 T5 的 prepare_t5_xsim.py，按 raw/sources.json 编译。测试顶层只额外启用 CONTINUOUS_K=1，同时 bind U0 监控，保留原 AXI 及 Golden 接口。XSim 用原 T5 packet/gold/schedule 参数，压力重放增加 STRESS。用 reports/P7-001/20261201-u0b-int8/raw/check_t5_cycles.py 复算两个日志。BOARD、ROUTE、独立候选验收和整机性能未运行。

## 100 MHz OOC 合成

同源仅切换 CONTINUOUS_K，综合对象为 m7_projection_work（T5_PANEL_CACHE=1），器件 xc7z020clg400-2。基线和候选 LUT 12,475→12,399，FF 7,185→7,051，RAMB36/RAMB18 18/2、DSP 192 持平。10 ns 约束下 OOC WNS +2.212→+2.403 ns，WHS +0.179 ns。OOC 未覆盖顶级 I/O、FPGA 实际时钟偏斜和 route。

复跑在 build/u5-ooc 创建 u5.xdc（clk_compute 10 ns），用 raw/synth-ooc.tcl 的 root、生成常量、开关 0/1、报告前缀参数执行 Vivado batch，完整 log 和 PPA 在 raw。
