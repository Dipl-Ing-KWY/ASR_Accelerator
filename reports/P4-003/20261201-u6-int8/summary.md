# U6 结果 TX 基线

绑定 T5 53c3208。使用独立确定性字序和同步一拍 RAM 模型，检查地址、INT32 原位打包、奇数尾项、TLAST、背压稳定性、任意已有首 beat 的 cancel/drain 及字节计数。原 RTL 满 16×16 tile 128 beat，从首个到最后一个握手占 382 拍（拍间隔 3）。5 项定向场景通过。当前 raw 中是基线仿真和新判据，候选仍需 +require_ii1、联合 RTL、同频 PPA 和板级对照。

~~~powershell
$constants='D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t5/build/t5-product-final/generated/p1006_reference_constants.sv'
iverilog -g2012 -s tb_u6_tx_rate -o build/u6-int8/baseline.vvp $constants pl/rtl/dataflow/axis_tx_packer.sv reports/P4-003/20261201-u6-int8/raw/tb_u6_tx_rate.sv
vvp build/u6-int8/baseline.vvp
~~~
