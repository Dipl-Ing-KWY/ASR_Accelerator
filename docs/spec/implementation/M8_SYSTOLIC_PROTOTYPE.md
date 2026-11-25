# M8 输出驻留脉动阵列原型

适用 profile 为 [m8-os-systolic-synthetic-v1](../../../configs/verification/m8_systolic_synthetic.json)，`deployable=false`。关联 M8.S01–S06 的原型子项、M00-IF-014、M08-NUM-002/003/005/006、M08-TM-001/002/003、M08-ERR-001，以及 T-COMPUTE-01/02/03。沿用[公共合同](../00_INTERFACE_CONTRACT.md)与 [M8 父规格](../08_COMPUTE_ENGINE.md)的事务语义。折叠实现的单向量在途约束与周期公式属于折叠 profile。阵列采用以下边沿规则，真实子图和部署参数仍由 P1-005/006、P4-001 确定。

## 顶层信号

`compute_engine_top` 参数为 `M_ROWS`、`N_COLS`、`MAX_SLICE_K`、`MAX_TOTAL_K`、`ACC_WIDTH`，验证值由 profile 注入。单时钟 `clk_compute`；`rst_compute` 同步高有效；`cancel` 同步中止。每次 `valid && ready` 在时钟上升沿表示一次事务。除单独注明外，同一通道的 payload 与 `valid` 在背压下保持稳定。

| 通道 | 信号与位宽 |
|---|---|
| 请求 | `tile_req_valid/ready`；`tile_req_tag[31:0]`、`tile_req_slice_id[15:0]`；单 bit `tile_req_first_k`、`tile_req_last_k`；`tile_req_m_valid/n_valid/k_valid[15:0]`；`tile_req_k0/batch/m0/n0/arith_cfg[31:0]`；单 bit `tile_req_a_signed/b_signed`；`tile_req_za/zb[7:0]` |
| 操作数 | `mac_valid/ready`；`mac_tag[31:0]`、`mac_slice_id/mac_q[15:0]`、`mac_a[8*M_ROWS-1:0]`、`mac_b[8*N_COLS-1:0]`。最低字节对应行或列 0 |
| 结果 | `result_valid/ready`；`result_tag[31:0]`、`result_row/result_col[15:0]`、有符号 `result_value[ACC_WIDTH-1:0]`、`result_last` |
| 分片响应 | `slice_rsp_valid/ready`；`slice_rsp_tag[31:0]`、`slice_rsp_slice_id[15:0]`、`slice_rsp_last_k` |
| 状态 | `fault`、`quiescent`；16-bit `accepted_count`、`committed_count` 为本原型仿真观测端口，计数在新片接受时重新开始，在取消、故障或复位时清零 |

本原型算术 `arith_cfg=0`。A 和 B 各自选择有符号或无符号 8-bit，`za`/`zb` 用与各自操作数相同的类型解释，分别作为标量零点使用。9-bit 有符号差值范围为 `[-255,255]`，乘法使用完整有符号精度。累加器保存精确整数，最终输出累加值。验证 profile 的 `4096 × 255² = 266342400` 小于 `2³¹−1`。其他参数组合的累加位宽须满足相同上界，运行时拒绝超过 `MAX_TOTAL_K` 的请求。bias、requant、轴参数与其它算术配置留给后续 profile。

## PE、推进和提交

PE `(m,n)` 保存 `C[m,n]`。A 从左向右传，B 从上向下传。输入在第 `m` 行错开 `m` 拍，在第 `n` 列错开 `n` 拍。两个操作数的 valid 同时到达且 `(m,n)` 在有效范围内时，PE 更新一次累加。valid 随传递路径传播，输入缺拍作为空拍推进。全部寄存器与 PE 在同一时钟域，数组内没有跨时钟握手。

固定提交偏移 `D = M_ROWS + N_COLS - 2`。一个合法 `mac` 在边沿 `e` 被接受时，PE `(0,0)` 在同一边沿使用该向量，PE `(m,n)` 在 `e+m+n` 使用它。本向量在边沿 `e+D` 提交，尾部 Tile 也用这个固定偏移。`1×1` 的 `D=0`，接受与实际提交同边沿。对于更大 Tile，在连续合法输入时允许多个 K 向量在途，稳定接收速率为每拍一个；停发输入时阵列继续推进。无效行列不累加、不产生逻辑结果。逻辑算术和接口时序可通过独立参考及实际作业样本检验。

## 事务及故障边沿

- `IDLE` 仅接受 `first_k=1`、`slice_id=0`、`k0=0` 的请求；第一次合法请求的接受边沿初始化本 work 的全部 PE 累加器。从下一边沿起可接受 `mac`。有效行列和每片 K 均大于零且在配置上界内。
- 非首片仅在前片响应被消费后接受。tag、有效行列、batch、m0/n0、算术配置、signedness 与零点保持一致。`slice_id` 增一，`k0` 等于已完成的有效 K 总数，允许末片缩短。后续片保持所有 PE 部分和。
- 每片的合法 `mac_q` 从 0 增到 `k_valid−1`，tag 和 slice 身份与请求匹配。接受满 `k_valid` 后撤销 `mac_ready` 并排空。最后提交边沿之后，非末片进入分片响应，末片开始按有效行优先顺序输出。最后一个结果握手后才产生末片响应。为同一片等待结果或响应背压时不会复用累加状态。
- 接受非法参数、片序或 `mac` 身份时，置 sticky `fault` 并同步丢弃在途与待发结果。`fault` 由 `rst_compute` 清除。复位优先，其次 cancel，再处理握手。复位或 cancel 有效的周期屏蔽握手，清控制/阵列 valid，丢弃旧成功，保留已有 sticky fault 到复位。下一次合法首请求重新初始化累加器。
- `quiescent=1` 表示上下文无效且所有在途及待发结果已经失效。`BETWEEN` 仍保存跨片累加时为 0。此原型的流水 valid 可同步清空，故 cancel 或 fault 边沿之后可进入静止状态。

## 验证与综合范围

独立整数参考应按 `m,n,k` 顺序计算，数值比较逐元素精确匹配。测试覆盖 1×1 同边沿提交、2×2、2×3 和 4×4 错拍、多 K 在途、输入空拍、非满 Tile、混合 signedness/非零零点/极值、跨 K 分片、输出和响应背压、非法请求、cancel 与复位后的新 work。综合使用 profile 的器件和探索时钟约束，输出实际 LUT/FF/DSP/BRAM 利用率与综合时序估计。真实 M7 供数、部署量化、布局资源预算和板级吞吐是后续验收。

4×4 提供独立的 JTAG 自检，使用两片 K 和固定整数预期值核对板上累加与响应。[仿真与综合](../../../reports/P4-002/20261121-systolic-icarus-synth/summary.md) · [板上重跑](../../verification/PL_BOARD_SMOKE.md) · [板上执行](../../../reports/P4-002/20261121-systolic-board/summary.md)
