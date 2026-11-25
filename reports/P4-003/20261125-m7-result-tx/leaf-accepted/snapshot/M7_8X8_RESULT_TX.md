# M7 8×8 结果写入与输出子路径

本节细化 [M7.S05/S06](07_DATAFLOW_BUFFER_IMPL.md#m7-s05)。适用于 P1-006 固定 INT32 累加输出和 64 位 AXIS，单时钟 `clk_compute`，同步高有效 `rst_compute`，每个 work 一个 final slice。父规格仍定义全 work 响应和故障范围。

## ResultStore (`result_store`)

- `start_valid/start_ready`，`start_tag[31:0]`，`start_m_valid/start_n_valid[15:0]`。只在空闲接单，尺寸为 1～8。由 top 在最后一个 `tile_req` 握手时同时握手开始。当前 M8 result 通道没有 slice ID 或动态类型，top 通过最后 slice 的独占窗口确定归属，通道数据类型固定为 INT32。
- `result_valid/result_ready`，`result_tag[31:0]`，`result_row/result_col[15:0]`，`result_value[31:0]`，`result_last`。坐标按有效宽度依次从 `(0,0)` 遍历，`last` 与最后坐标精确一致。tag、坐标或 last 错误的握手锁存 `fault` 且丢弃该值。合法握手占一个 pending write，下一个时钟沿提交。`all_results_received` 在最后合法接收后有效。`all_results_ready` 在最后写提交后有效。`result_words[6:0]` 为本次有效 INT32 字数。
- `rd_en`，`rd_pair_addr[4:0]`，`rd_valid`，`rd_data[63:0]`。每次请求读取连续两字，偶数索引在低 32 位，奇数在高 32 位。请求必须在 `all_results_ready` 后且在有效 pair 范围内。请求边沿后 `rd_valid` 对应响应一拍。奇数末 pair 的高位为零。`release_work` 在 TX 完成后释放 work，要求同期无读请求。
- cancel 优先于本地接收、写提交和启动，进入仅复位可离开的停机状态，丢弃待提交项。已发的读响应按既定时序返回，由下游丢弃。`quiescent` 在 idle/stopped 且内部无 pending write/read response 时为真。`fault` 在错误启动或错误结果时锁存至复位。

## AxisTxPacker (`axis_tx_packer`)

- `start_valid/start_ready` 和 `start_words[6:0]` 启动 1～64 字的帧。`rd_en/rd_pair_addr[4:0]` 请求一个 pair，等待 `rd_valid/rd_data[63:0]`，同时最多一个读请求或一个待发 beat。非法长度进入停机并锁存 `fault`。
- `m_axis_tvalid/m_axis_tready/m_axis_tdata[63:0]/m_axis_tkeep[7:0]/m_axis_tlast`。低 4 byte lane 对应偶数 word，偶数帧或非末拍 `TKEEP=0xff`，奇数帧末拍 `TKEEP=0x0f` 且高位为零。`TLAST` 只在末拍。`tx_bytes[8:0]` 自每次合法启动清零，只在 AXIS 握手后增加有效字节数。正常末拍握手后输出一拍 `tx_done` 并返回 idle。
- cancel 抑制启动、读请求和从响应构建新 beat，已有的 `TVALID` 连同 payload 不变，待其握手后仍计实际传输字节，但禁止 `tx_done`。在途读返回后丢弃。停机仅复位可恢复。`quiescent` 在 idle 或停机且无待发 beat、无在途读时为真。复位可清除在途状态和外部 beat。

## 组合时序

最后 slice 的收集开始早于首个 M8 result。最终 slice 响应只有在 `all_results_ready` 后才可握手。若当前最后 slice 已进入等待响应，而响应在所有结果接收前已有效，归类为协议错误。TX 在 feeder 已消耗最终响应后启动，work 成功响应须等待最后 AXIS beat 实际握手。任何 fault/cancel 禁止正常 work 响应；输出 quiescent 必须等候已承诺 beat 和读响应清空。
