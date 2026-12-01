# U6 结果 TX 基线

绑定 T5 53c3208。使用独立确定性字序和同步一拍 RAM 模型，检查地址、INT32 原位打包、奇数尾项、TLAST、背压稳定性、任意已有首 beat 的 cancel/drain 及字节计数。原 RTL 满 16×16 tile 128 beat，从首个到最后一个握手占 382 拍（拍间隔 3）。5 项定向场景通过。当前 raw 中是基线仿真和新判据，候选仍需 +require_ii1、联合 RTL、同频 PPA 和板级对照。

~~~powershell
$constants='D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t5/build/t5-product-final/generated/p1006_reference_constants.sv'
iverilog -g2012 -s tb_u6_tx_rate -o build/u6-int8/baseline.vvp $constants pl/rtl/dataflow/axis_tx_packer.sv reports/P4-003/20261201-u6-int8/raw/tb_u6_tx_rate.sv
vvp build/u6-int8/baseline.vvp
~~~

## 叶级预读候选

采用两个 AXIS beat 的寄存器 FIFO。credit 同时覆盖已排队 beat 和在途同步 RAM 读，输出握手同拍归还一个 credit。取消时保留已承诺的队首，释放从未对外呈现的尾项并等待 RAM 响应排空。保持原 INT32、TKEEP、TLAST、tx_bytes 与末握手完成规则。单因素候选分支，未合入 U1～U3。

| 检查 | T5 | U6 候选 |
|---|---:|---:|
| 16×16 tile 128 个 beat，首尾握手跨越 | 382 拍 | 128 拍 |
| 双投影 48 work 联合 RTL，常 ready M6 | 195,696 拍 | 183,504 拍 |
| 双投影 48 work 联合 RTL，背压 M6 | 244,703 拍 | 216,255 拍 |
| 结果打包器 OOC LUT/FF | 38/99 | 131/170 |
| 结果打包器 OOC WNS/WHS, ns | +5.783/+0.180 | +6.530/+0.180 |

TX/RX 仍为 1,278,336/49,152 B。联合重放逐拍对比独立 Golden，两个压力配置均通过。现有 8×8 leaf 188 项检查通过。OOC 使用 100 MHz、xc7z020clg400-2，叶子无 BRAM/DSP，未包含整机 DMA、布局布线与 I/O 边界，WNS/WHS 只用于该范围。跨 work 结果重叠、独立验收、完整 route 和板测尚未运行，deployable=false。

复跑：候选 Icarus 命令与上方一致，vvp 增加 +require_ii1。联合 RTL 使用 raw/joint-fixture.json 的源清单，生成步骤用原 T5 prepare_t5_xsim.py，输入 U0a oracle 与冻结 T5 生成物，依次运行 xvlog -sv、xelab tb_t5_projection_m6 -s u6_joint -timescale 1ns/1ps，xsim --runall 传入 packet、gold、schedule 的 fixture 路径和可选 STRESS。OOC 在 build/u6-ooc 使用 raw/synth-ooc.tcl，传入生成常量包、候选或基线 axis_tx_packer.sv、报告前缀，u6.xdc 设置 clk_compute 10 ns。
