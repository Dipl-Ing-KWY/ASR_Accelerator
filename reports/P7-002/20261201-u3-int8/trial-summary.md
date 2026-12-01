# U3 BTT17 离线组原型

基于 028a0f2，T5 实现祖先 53c3208，计划 main 55d0b34 v2.0。隔离试验顶层 navigator_u3_group_trial 保持原 M6 控制器和单 work 计算叶，以同源临时组表配置一次外部 START、两个内部 work。既有生产顶层、UAPI、驱动与板包路径无变化。新增离线 ABI 仅用于该试验，deployable=false。

- 选择 OUT M0,N0 和 M0,N16，一个 T5 FILL→HIT 组。TX 116,752 B、RX 2,048 B，外部只保留组末 TLAST。每次内部退休检查同 tag、实际输入/输出和叶子响应。组间清理 panel，结果 tile-major。
- steady 与背压各通过独立 U0a TX/INT32 数据逐 beat 对照。无提前组级 DONE，最终只接受一个 DONE。错组合长度、早 TLAST、中间错误 TKEEP、缺末 TLAST、输出背压中 ABORT、协调 RTL 复位后再提交均通过。
- 实验发现 ABORT 提交同拍的 panel invalidate 必须伴随叶子取消。缺这条即时取消通路时，feeder 报伪协议错误，见两次失败日志。在候选中把 abort_commit_active 同拍送到叶子 cancel 后，已呈现的 beat 依旧稳定，测试只见 ABORTED。
- 模型预测 BTT19 的四个完整组大小和输出顺序在 raw/group-ledger.json。未经正式组协议冻结与 M5/DMA/DT 集成。未验证 BTT19、真实物理 IRQ、DMA 停写与板级恢复。离线 RTL PASS 仅限此试验。SYNTH/ROUTE/BOARD/PERF 单列，尚无该快照的正式发布判定。

## 复跑

从原 T5 生成包运行 raw/prepare_group_profile.py，生成 build/u3-trial 中的 C/SV 常量、manifest 和 group 描述。raw/make_group_tb.py 从原 T5 AXI-Lite driver 与 raw/group_scenario.svfrag 生成测试顶层。取 U0a 独立向量转成 XSim packet.hex/golden.hex，复用 U0b 工具。xvlog -sv 编译 raw/trial-source-hashes.json 的源清单，更新文件见 raw/trial-final-delta-hashes.json。xelab tb_u3_group -s u3_group_abort -timescale 1ns/1ps，xsim --runall 并传 packet=packet.hex、gold=golden.hex，压力再加 STRESS。逻辑组发布独立检查为 python raw/publication_oracle.py。

## 评审和续跑

Astra 架构评审接受 30a0c1e 对指定双 work 的离线可行性。公共接口 M00-IF-009/M00-TM-003 的每 work packet/三方完成语义需要另立版本组合同，M5 不得当作已经满足。评审指出首版 STOP 不接收丢弃输入，且组内共用 tag。在独立试验中修正 STOP/ABORT 的接收丢弃、保留外部已呈现输出、为两个叶 work 使用可区分 tag，并增加上游迟到数据的负例。M6 状态/读回仍使用外层 tag，同 fd 重试和 DMA 物理停机尚待。

30a0c1e 的 100 MHz OOC 负例 WNS −1.458 ns，主要路径从 AXI 写命令经 abort、AXIS ready 及宽字节计数到 M6 状态。候选顶层把外部 fire 与 TKEEP 在输入计数前寄存一拍，状态终止前要求没有在途计数事件。保持真实握手计数，对应控制/算术和错帧复跑保存在 raw/trial-staged*。原 30a0c1e 的 PPA 见 raw/unpipelined-trial-*.rpt。系统路由、物理 IRQ、DMA stop/旧回调以及末组失败零发布均需后续独立证据。

最终寄存候选 7dd9a19 的 OOC 100 MHz WNS +0.842 ns、WHS +0.179 ns、TNS/THS=0。资源 12,665 LUT、7,120 FF、18 RAMB36、2 RAMB18、192 DSP。原方案关键路径已离开输入 fire 的宽计数环。执行与时序报告见 raw/trial-synth-staged.log、raw/trial-timing.rpt 与 raw/trial-utilization.rpt。此范围为离线核，不含 BD 和板级时钟/IO/route。

Vivado 在独立 build/u3-ooc-staged 目录使用 raw/trial-synth.tcl、T5 生成常量包、候选生成 M6 包、10 ns 的 u3.xdc。首次未寄存候选的 OOC 数据保留为 raw/unpipelined-trial-*.rpt，同时归档初次试验日志。
