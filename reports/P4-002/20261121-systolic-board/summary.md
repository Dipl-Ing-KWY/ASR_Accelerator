# P4-002 4×4 脉动阵列板上自检

2026-11-21，领航者 XC7Z020，Vivado 2025.2，`deployable=false`。通过 Digilent JTAG 临时加载 PL bitstream，使用 U18 板载 50 MHz 时钟。JTAG VIO 送出启动与复位，读回 `done/pass/signature`。每轮在启动前读到全零，运行后读到 `1 1 4D385041`，共 **3/3 PASS**。[JTAG 日志](raw/jtag.log) · [对应构建日志](raw/build.log)

本自检为 M8.S01–S06 与 T-COMPUTE-01/02/03 的合成矩阵子项。第一片传两个 K 向量，第二片传一个。A 为 signed，B 为 unsigned，标量零点分别为 −1 和 2。板内监视器检查两片的 tag、片号、接受与提交计数，并在验证了 16 个逐行输出后接受末片响应。预期值由独立整数参考按物理行列计算，检查矩阵为：

```text
 27  -1 -24  20
 -8  32  31  -8
  4   2  32  11
 20  22  -2  13
```

50 MHz 下本自检实现的 setup WNS 为 +9.120 ns，hold WHS 为 +0.075 ns。包括 VIO 和测试监视器的 bitstream 占 3,039 LUT、2,188 FF、0 DSP、0 BRAM。阵列 OOC 合成口径另见[主机原型结果](../20261121-systolic-icarus-synth/summary.md)。[布线后时序](raw/timing_summary.rpt) · [实现资源](raw/utilization.rpt) · [DRC](raw/drc.rpt)

两个 Vivado 命令均退出 0。源码、profile、构建日志与 bitstream 哈希见[清单](manifest.json)。此验证从板内固定向量到板内自检，M7 供数、DMA、模型量化和完整 P4-005 板测继续待验。
