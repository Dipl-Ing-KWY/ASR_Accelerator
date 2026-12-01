# U3 BTT17 离线组原型

基于 028a0f2，T5 实现祖先 53c3208，计划 main 55d0b34 v2.0。隔离试验顶层 navigator_u3_group_trial 保持原 M6 控制器和单 work 计算叶，以同源临时组表配置一次外部 START、两个内部 work。既有生产顶层、UAPI、驱动与板包路径无变化。新增离线 ABI 仅用于该试验，deployable=false。

- 选择 OUT M0,N0 和 M0,N16，一个 T5 FILL→HIT 组。TX 116,752 B、RX 2,048 B，外部只保留组末 TLAST。每次内部退休检查同 tag、实际输入/输出和叶子响应。组间清理 panel，结果 tile-major。
- steady 与背压各通过独立 U0a TX/INT32 数据逐 beat 对照。无提前组级 DONE，最终只接受一个 DONE。错组合长度、早 TLAST、中间错误 TKEEP、缺末 TLAST、输出背压中 ABORT、协调 RTL 复位后再提交均通过。
- 实验发现 ABORT 提交同拍的 panel invalidate 必须伴随叶子取消。缺这条即时取消通路时，feeder 报伪协议错误，见两次失败日志。在候选中把 abort_commit_active 同拍送到叶子 cancel 后，已呈现的 beat 依旧稳定，测试只见 ABORTED。
- 模型预测 BTT19 的四个完整组大小和输出顺序在 raw/group-ledger.json。未经正式组协议冻结与 M5/DMA/DT 集成。未验证 BTT19、真实物理 IRQ、DMA 停写与板级恢复。离线 RTL PASS 仅限此试验。SYNTH/ROUTE/BOARD/PERF 单列，尚无该快照的正式发布判定。

## 复跑

从原 T5 生成包运行 raw/prepare_group_profile.py，生成 build/u3-trial 中的 C/SV 常量、manifest 和 group 描述。raw/make_group_tb.py 从原 T5 AXI-Lite driver 与 raw/group_scenario.svfrag 生成测试顶层。取 U0a 独立向量转成 XSim packet.hex/golden.hex，复用 U0b 工具。xvlog -sv 编译 raw/trial-source-hashes.json 的源清单，更新文件见 raw/trial-final-delta-hashes.json。xelab tb_u3_group -s u3_group_abort -timescale 1ns/1ps，xsim --runall 并传 packet=packet.hex、gold=golden.hex，压力再加 STRESS。逻辑组发布独立检查为 python raw/publication_oracle.py。
