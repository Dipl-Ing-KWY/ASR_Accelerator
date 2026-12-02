`default_nettype none

// Test-only serial executor for one complete 12-leaf BTT19 M panel.
module m7_u3_btt19_group_trial #(
    parameter bit CONTINUOUS_K = 1'b0
) (
    input wire logic clk_compute, rst_compute,
    input wire logic work_req_valid,
    output logic work_req_ready,
    input wire logic [31:0] work_req_tag, work_req_block_id, work_req_shape_id, work_req_work_id,
    input wire logic [31:0] work_req_expect_in_bytes, work_req_expect_out_bytes,
    input wire logic work_rsp_ready,
    output logic work_rsp_valid,
    output logic [31:0] work_rsp_tag, work_rsp_in_bytes, work_rsp_out_bytes,
    output logic m7_fault_valid, m7_quiescent,
    output logic [31:0] m7_fault_tag, m7_fault_code,
    input wire logic cancel_req, abort_commit_active, panel_invalidate,
    input wire logic [63:0] panel_job_gen,
    input wire logic s_axis_tvalid, input wire logic [63:0] s_axis_tdata,
    input wire logic [7:0] s_axis_tkeep, input wire logic s_axis_tlast,
    output logic s_axis_tready,
    output logic m_axis_tvalid, output logic [63:0] m_axis_tdata,
    output logic [7:0] m_axis_tkeep, output logic m_axis_tlast,
    input wire logic m_axis_tready
);
    import m6_control_params_pkg::*;
    import m7_u3_btt19_group_params_pkg::*;
    import p1006_reference_constants::*;

    localparam integer GROUP_TX_W = $clog2(BTT19_MAX_GROUP_TX_BYTES + 1);
    localparam integer GROUP_RX_W = $clog2(BTT19_MAX_GROUP_RX_BYTES + 1);
    localparam integer LEAF_TX_W = $clog2(BTT19_MAX_LEAF_TX_BYTES + 1);
    localparam integer LEAF_RX_W = $clog2(BTT19_LEAF_RX_BYTES + 1);
    localparam integer LEAF_OUT_W = $clog2(TILE_M * TILE_N * 4 + 1);

    typedef enum logic [2:0] {IDLE, REQUEST, WORK, CLEAR_CACHE, RESPONSE, STOP} group_state_t;
    group_state_t state_q;
    logic [3:0] leaf_index_q;
    logic [31:0] parent_tag_q, selector_q, block_id_q, shape_id_q;
    logic [31:0] expected_tx_q, expected_rx_q, fault_code_q;
    logic [GROUP_TX_W-1:0] group_tx_left_q, group_tx_total_q;
    logic [GROUP_RX_W-1:0] group_rx_left_q, group_rx_total_q;
    logic [LEAF_TX_W-1:0] leaf_tx_left_q;
    logic [LEAF_RX_W-1:0] leaf_rx_left_q;
    logic [GROUP_TX_W-1:0] group_tx_left_after, group_tx_total_after;
    logic [GROUP_RX_W-1:0] group_rx_left_after, group_rx_total_after;
    logic [LEAF_TX_W-1:0] leaf_tx_left_after;
    logic [LEAF_RX_W-1:0] leaf_rx_left_after;

    logic [223:0] leaf_desc;
    logic [31:0] leaf_work_id, leaf_m0, leaf_n0, leaf_tx_bytes, leaf_rx_bytes;
    logic [15:0] leaf_k, leaf_m_valid, leaf_n_valid;
    logic [1:0] leaf_cache_cmd;
    logic leaf_panel_job_last;
    logic [31:0] leaf_child_tag;
    logic leaf_req_valid, leaf_ready, leaf_rsp_valid, leaf_rsp_ready;
    logic [31:0] leaf_rsp_tag;
    logic [LEAF_OUT_W-1:0] leaf_rsp_bytes;
    logic leaf_quiet, leaf_fault;
    logic [1:0] leaf_fault_class;
    logic leaf_in_ready, leaf_in_last, leaf_out_last, leaf_cancel;
    logic leaf_req_fire, leaf_rsp_fire, local_retire;
    logic input_ready, post_group_ready, discard_input;
    logic active_input_fire, post_group_input_fire, active_output_fire;
    logic bad_in, bad_out, bad_rsp, final_group_bad;

    assign leaf_desc = lookup_leaf(selector_q, leaf_index_q);
    assign leaf_work_id = leaf_desc[223:192];
    assign leaf_m0 = leaf_desc[191:160];
    assign leaf_n0 = leaf_desc[159:128];
    assign leaf_k = leaf_desc[127:112];
    assign leaf_m_valid = leaf_desc[111:96];
    assign leaf_n_valid = leaf_desc[95:80];
    assign leaf_cache_cmd = leaf_desc[79:78];
    assign leaf_panel_job_last = leaf_desc[77];
    assign leaf_tx_bytes = leaf_desc[76:45];
    assign leaf_rx_bytes = leaf_desc[44:13];

    // The parent tag is retained for M6; internal leaf tags are parent+j.
    assign leaf_child_tag = parent_tag_q + {28'd0, leaf_index_q};
    assign work_req_ready = (state_q == IDLE) && leaf_ready && !cancel_req && !abort_commit_active;
    assign work_rsp_valid = (state_q == RESPONSE) && !abort_commit_active && !cancel_req &&
                            !m7_fault_valid && !post_group_input_fire;
    assign work_rsp_tag = parent_tag_q;
    assign work_rsp_in_bytes = {{(32-GROUP_TX_W){1'b0}}, group_tx_total_q};
    assign work_rsp_out_bytes = {{(32-GROUP_RX_W){1'b0}}, group_rx_total_q};
    assign m7_fault_valid = (fault_code_q != ERR_NONE) || leaf_fault;
    assign m7_fault_tag = parent_tag_q;
    assign m7_fault_code = fault_code_q != ERR_NONE ? fault_code_q :
                           leaf_fault_class == 2'd1 ? ERR_M7_INPUT :
                           leaf_fault_class == 2'd2 ? ERR_M7_COMPUTE :
                           leaf_fault_class == 2'd3 ? ERR_M7_OUTPUT : ERR_M7_UNKNOWN;
    assign m7_quiescent = leaf_quiet &&
                          ((state_q == IDLE) || (state_q == RESPONSE) || (state_q == STOP));

    assign leaf_req_valid = (state_q == REQUEST) && !cancel_req && !abort_commit_active;
    assign leaf_req_fire = leaf_req_valid && leaf_ready;
    assign leaf_rsp_ready = (state_q == WORK) && !cancel_req && !abort_commit_active;
    assign leaf_rsp_fire = leaf_rsp_valid && leaf_rsp_ready;
    assign group_tx_left_after = group_tx_left_q -
                                 ((active_input_fire && (group_tx_left_q != 0)) ? GROUP_TX_W'(8) : GROUP_TX_W'(0));
    assign group_tx_total_after = group_tx_total_q +
                                  (active_input_fire ? GROUP_TX_W'(8) : GROUP_TX_W'(0));
    assign group_rx_left_after = group_rx_left_q -
                                 ((active_output_fire && (group_rx_left_q != 0)) ? GROUP_RX_W'(8) : GROUP_RX_W'(0));
    assign group_rx_total_after = group_rx_total_q +
                                  (active_output_fire ? GROUP_RX_W'(8) : GROUP_RX_W'(0));
    assign leaf_tx_left_after = leaf_tx_left_q -
                                ((active_input_fire && (leaf_tx_left_q != 0)) ? LEAF_TX_W'(8) : LEAF_TX_W'(0));
    assign leaf_rx_left_after = leaf_rx_left_q -
                                ((active_output_fire && (leaf_rx_left_q != 0)) ? LEAF_RX_W'(8) : LEAF_RX_W'(0));
    assign bad_rsp = (leaf_rsp_tag != leaf_child_tag) || (leaf_tx_left_after != 0) ||
                     (leaf_rx_left_after != 0) || (32'(leaf_rsp_bytes) != leaf_rx_bytes);
    assign local_retire = leaf_rsp_fire && !bad_rsp && !bad_in && !bad_out && !leaf_fault;
    assign leaf_cancel = cancel_req || abort_commit_active || (fault_code_q != ERR_NONE);

    assign discard_input = (state_q == STOP) || cancel_req || abort_commit_active || m7_fault_valid;
    assign input_ready = (state_q == WORK) && (group_tx_left_q != 0) &&
                         (leaf_tx_left_q != 0) && leaf_in_ready && !discard_input;
    // Keep draining during coordinated stop. Also expose an unexpected tail
    // while the final output/cache-clear sequence is still live so it fails
    // this group instead of being mistaken for a second request.
    assign post_group_ready = ((state_q == CLEAR_CACHE) || (state_q == RESPONSE)) && !discard_input;
    assign s_axis_tready = !rst_compute &&
                           (discard_input || input_ready || post_group_ready ||
                            ((state_q == WORK) && (group_tx_left_q == 0)));
    assign active_input_fire = s_axis_tvalid && s_axis_tready && !rst_compute &&
                               !discard_input && (state_q == WORK);
    assign post_group_input_fire = s_axis_tvalid && s_axis_tready && !rst_compute &&
                                   !discard_input && post_group_ready;
    assign bad_in = (active_input_fire &&
                     ((s_axis_tkeep != 8'hff) || (s_axis_tlast != (group_tx_left_q == GROUP_TX_W'(8))) ||
                      (group_tx_left_q == 0))) || post_group_input_fire;

    assign leaf_in_last = leaf_tx_left_q == LEAF_TX_W'(8);
    assign m_axis_tlast = leaf_out_last && (leaf_index_q == BTT19_LEAF_COUNT - 1'b1);
    assign active_output_fire = m_axis_tvalid && m_axis_tready && !rst_compute &&
                                (state_q == WORK) && !discard_input;
    assign bad_out = active_output_fire &&
                     ((m_axis_tkeep != 8'hff) || (leaf_rx_left_q == 0) ||
                      (leaf_out_last != (leaf_rx_left_q == LEAF_RX_W'(8))));
    assign final_group_bad = (leaf_index_q == BTT19_LEAF_COUNT - 1'b1) &&
                             ((group_tx_left_after != 0) || (group_rx_left_after != 0) ||
                              (group_tx_total_after != GROUP_TX_W'(expected_tx_q)) ||
                              (group_rx_total_after != GROUP_RX_W'(expected_rx_q)));

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= IDLE;
            leaf_index_q <= 0;
            parent_tag_q <= 0;
            selector_q <= 0;
            block_id_q <= 0;
            shape_id_q <= 0;
            expected_tx_q <= 0;
            expected_rx_q <= 0;
            fault_code_q <= ERR_NONE;
            group_tx_left_q <= '0;
            group_tx_total_q <= '0;
            group_rx_left_q <= '0;
            group_rx_total_q <= '0;
            leaf_tx_left_q <= '0;
            leaf_rx_left_q <= '0;
        end else if ((active_input_fire && bad_in) || post_group_input_fire || bad_out ||
                     (leaf_rsp_fire && bad_rsp)) begin
            fault_code_q <= (active_input_fire && bad_in) || post_group_input_fire ? ERR_M7_INPUT : ERR_M7_OUTPUT;
            state_q <= STOP;
        end else if (cancel_req || abort_commit_active || leaf_fault) begin
            state_q <= STOP;
        end else begin
            if (active_input_fire) begin
                if (group_tx_left_q != 0) begin
                    group_tx_left_q <= group_tx_left_q - GROUP_TX_W'(8);
                    group_tx_total_q <= group_tx_total_q + GROUP_TX_W'(8);
                end
                if (leaf_tx_left_q != 0)
                    leaf_tx_left_q <= leaf_tx_left_q - LEAF_TX_W'(8);
            end
            if (active_output_fire) begin
                if (group_rx_left_q != 0) begin
                    group_rx_left_q <= group_rx_left_q - GROUP_RX_W'(8);
                    group_rx_total_q <= group_rx_total_q + GROUP_RX_W'(8);
                end
                if (leaf_rx_left_q != 0)
                    leaf_rx_left_q <= leaf_rx_left_q - LEAF_RX_W'(8);
            end
            case (state_q)
                IDLE: if (work_req_valid && work_req_ready) begin
                    parent_tag_q <= work_req_tag;
                    selector_q <= work_req_work_id;
                    block_id_q <= work_req_block_id;
                    shape_id_q <= work_req_shape_id;
                    expected_tx_q <= work_req_expect_in_bytes;
                    expected_rx_q <= work_req_expect_out_bytes;
                    leaf_index_q <= 0;
                    group_tx_left_q <= GROUP_TX_W'(work_req_expect_in_bytes);
                    group_tx_total_q <= '0;
                    group_rx_left_q <= GROUP_RX_W'(work_req_expect_out_bytes);
                    group_rx_total_q <= '0;
                    leaf_tx_left_q <= '0;
                    leaf_rx_left_q <= '0;
                    fault_code_q <= ERR_NONE;
                    if (!group_valid(work_req_block_id, work_req_shape_id, work_req_work_id,
                                     work_req_expect_in_bytes, work_req_expect_out_bytes) ||
                        (work_req_tag == 0) || (work_req_tag > 32'hffff_fff4) ||
                        (lookup_leaf(work_req_work_id, 4'd0) == '0)) begin
                        fault_code_q <= ERR_SELECTION;
                        state_q <= STOP;
                    end else begin
                        state_q <= REQUEST;
                    end
                end
                REQUEST: if (leaf_req_fire) begin
                    leaf_tx_left_q <= LEAF_TX_W'(leaf_tx_bytes);
                    leaf_rx_left_q <= LEAF_RX_W'(leaf_rx_bytes);
                    state_q <= WORK;
                end
                WORK: if (leaf_rsp_fire && !bad_rsp) begin
                    if (leaf_index_q == BTT19_LEAF_COUNT - 1'b1) begin
                        if (final_group_bad) begin
                            fault_code_q <= ERR_RSP_IN;
                            state_q <= STOP;
                        end else begin
                            state_q <= CLEAR_CACHE;
                        end
                    end else begin
                        leaf_index_q <= leaf_index_q + 1'b1;
                        state_q <= REQUEST;
                    end
                end
                CLEAR_CACHE: if (leaf_quiet) state_q <= RESPONSE;
                RESPONSE: if (work_rsp_valid && work_rsp_ready) state_q <= IDLE;
                default: state_q <= STOP;
            endcase
        end
    end

    m7_projection_work #(.T5_PANEL_CACHE(1'b1), .CONTINUOUS_K(CONTINUOUS_K)) work_leaf (
        .clk_compute, .rst_compute, .cancel(leaf_cancel), .abort_commit_active,
        .work_valid(leaf_req_valid), .work_ready(leaf_ready), .work_tag(leaf_child_tag),
        .work_m0(leaf_m0), .work_n0(leaf_n0),
        .work_m_valid(leaf_m_valid), .work_n_valid(leaf_n_valid), .work_k_total(leaf_k),
        .s_axis_tvalid(s_axis_tvalid && (state_q == WORK) && (leaf_tx_left_q != 0) &&
                       !bad_in && !discard_input),
        .s_axis_tdata, .s_axis_tkeep, .s_axis_tlast(leaf_in_last), .s_axis_tready(leaf_in_ready),
        .m_axis_tvalid, .m_axis_tready, .m_axis_tdata, .m_axis_tkeep, .m_axis_tlast(leaf_out_last),
        .work_rsp_valid(leaf_rsp_valid), .work_rsp_ready(leaf_rsp_ready), .work_rsp_tag(leaf_rsp_tag),
        .work_rsp_bytes(leaf_rsp_bytes), .fault(leaf_fault), .fault_class(leaf_fault_class), .quiescent(leaf_quiet),
        .panel_cache_cmd(leaf_cache_cmd), .panel_job_gen,
        .panel_block_id(block_id_q[7:0]), .panel_shape_id(shape_id_q[7:0]),
        .panel_job_last(leaf_panel_job_last), .panel_retire_ok(local_retire),
        .panel_retire_tag(leaf_child_tag), .panel_invalidate(panel_invalidate || (state_q == CLEAR_CACHE))
    );
endmodule

`default_nettype wire
