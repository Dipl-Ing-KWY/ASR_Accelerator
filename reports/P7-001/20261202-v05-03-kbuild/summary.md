# V05-03 BTT19 M5 精确 TX 槽

基线为 `c526b718f12aa8c671750997cce2efaadfa0e0b5`。开发板验收合并到后续。候选默认关闭，由 BTT19 模块参数 `btt19_exact_tx_slots=1` 显式选择。沿用 U1 以精确 coherent 容量减少实际尾区的办法。T5 按自己的构建开关选择旧精确槽方案。[V05-03 计划](../../../docs/DEVELOPMENT_PLAN_V0.5.md#6-v05-03group-aware-ps-热路径) · [历史 U1](../../P7-002/20261201-u1-exact/summary.md)

OUT 继续使用 505,952 B 容量。FFN3 可选独立的 133,216 B 容量。两者各有 8 B 前界和 64 B 尾界。M5 在接纳整个 job、上一组已退休后绑定该 job 的 TX 槽，两组沿用同一槽，RX 仍复用。输入快照、有效 TX 全检、RX 实际长度和 guard、发布与隔离逻辑沿用 BTT19 合同。

由冻结的四组表计算，每 Decode 的两个 FFN3 组共少填充 745,472 B 尾区，也少复读校验 745,472 B。请求的 coherent 容量增加 133,288 B，从 518,384 B 增至 651,672 B，实际 CMA 和分配代价待统一板验。DDR 至 PL 的 TX 仍为 1,278,336 B。开启 `profile_detail` 可记录实际槽、尾区、staging 和校验时间，板端配对输出来判断是否采用候选。

新增手动离线编译入口以固定 Xilinx Linux 提交 `31626ef92ff11f9d3dee01926720572666fcc65a` 和本地 Navigator 启动审计的 [kernel.config](raw/navigator-kernel.config.gz) 为起点。未压缩配置 SHA-256 为 `486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486`。入口重建生成头并执行 `modules_prepare` 后用原 M5 构建入口编译 ARM32 对象。成套 PetaLinux 模块构建继续要求目标 `Module.symvers`。
