`default_nettype none
// BTT17 offline trial for the generated two-work OUT group.
module m7_u3_group_trial (
    input wire logic clk_compute, rst_compute,
    input wire logic work_req_valid,
    output logic work_req_ready,
    input wire logic [31:0] work_req_tag, work_req_block_id, work_req_shape_id,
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
    import p1006_reference_constants::*;
    localparam integer OUT_W = $clog2(TILE_M*TILE_N*4+1);
    localparam integer IN_GROUP_W = $clog2(WORK_U3_TRIAL_EXPECT_IN_BYTES+1);
    localparam integer OUT_GROUP_W = $clog2(WORK_U3_TRIAL_EXPECT_OUT_BYTES+1);

    typedef enum logic [2:0] {IDLE, REQUEST, WORK, CLEAR_CACHE, RESPONSE, STOP} group_state_t;
    group_state_t state_q;
    logic second_q;
    logic [31:0] tag_q, fault_code_q;
    logic [IN_GROUP_W-1:0] in_left_q;
    logic [OUT_GROUP_W-1:0] out_left_q;
    logic [IN_GROUP_W-1:0] in_total_q;
    logic [OUT_GROUP_W-1:0] out_total_q;
    logic leaf_ready, leaf_rsp_valid, leaf_rsp_ready, leaf_quiet, leaf_fault;
    logic leaf_in_ready, leaf_in_last, leaf_out_last, leaf_cancel;
    logic [31:0] leaf_rsp_tag;
    logic [OUT_W-1:0] leaf_rsp_bytes;
    logic [1:0] leaf_fault_class;
    logic input_ready, discard_input, input_fire, physical_out_fire;
    logic bad_in, bad_out, bad_rsp;
    logic [31:0] leaf_work_tag;
    logic leaf_req_valid, leaf_rsp_fire, local_retire;
    logic [31:0] expected_out;

    assign work_req_ready = state_q == IDLE && leaf_ready && !cancel_req && !abort_commit_active;
    assign work_rsp_valid = state_q == RESPONSE && !abort_commit_active && !cancel_req && !m7_fault_valid;
    assign work_rsp_tag = tag_q;
    assign work_rsp_in_bytes = {{(32-IN_GROUP_W){1'b0}},in_total_q};
    assign work_rsp_out_bytes = {{(32-OUT_GROUP_W){1'b0}},out_total_q};
    assign m7_quiescent = leaf_quiet && (state_q == IDLE || state_q == RESPONSE || state_q == STOP);
    assign m7_fault_valid = fault_code_q != ERR_NONE || leaf_fault;
    assign m7_fault_tag = tag_q;
    assign m7_fault_code = fault_code_q != ERR_NONE ? fault_code_q :
                           leaf_fault_class == 1 ? ERR_M7_INPUT :
                           leaf_fault_class == 2 ? ERR_M7_COMPUTE :
                           leaf_fault_class == 3 ? ERR_M7_OUTPUT : ERR_M7_UNKNOWN;

    assign leaf_req_valid = state_q == REQUEST && !cancel_req && !abort_commit_active;
    assign leaf_rsp_ready = state_q == WORK && !cancel_req && !abort_commit_active;
    assign leaf_rsp_fire = leaf_rsp_valid && leaf_rsp_ready;
    assign expected_out = second_q ? U3_WORK1_RX_BYTES : U3_WORK0_RX_BYTES;
    // Keep distinct internal tags within the group. The public status uses
    // the original tag and only reissues after an idle leaf.
    assign leaf_work_tag = tag_q ^ (second_q ? 32'h8000_0000 : 32'd0);
    assign bad_rsp = leaf_rsp_tag != leaf_work_tag || in_left_q != 0 || out_left_q != 0 ||
                     32'(leaf_rsp_bytes) != expected_out;
    assign local_retire = leaf_rsp_fire && !bad_rsp;
    assign leaf_cancel = cancel_req || abort_commit_active || fault_code_q != ERR_NONE;

    // The boundary of each internal packet is regenerated from the ROM
    // length. The only legal external TLAST is the end of the second work.
    assign discard_input = state_q == STOP || cancel_req || abort_commit_active || m7_fault_valid;
    assign input_ready = state_q == WORK && in_left_q != 0 && leaf_in_ready && !discard_input;
    assign s_axis_tready = !rst_compute && (discard_input || input_ready);
    // M6 counts all external fires, including beats dropped during stopping.
    // The local work ledger and the leaf only observe the live input window.
    assign input_fire = s_axis_tvalid && input_ready && !rst_compute;
    assign leaf_in_last = in_left_q == IN_GROUP_W'(8);
    assign bad_in = s_axis_tkeep != 8'hff || s_axis_tlast != (leaf_in_last && second_q);
    assign m_axis_tlast = leaf_out_last && second_q;
    // Do not mask an already presented output when entering STOP.
    assign physical_out_fire = m_axis_tvalid && m_axis_tready;
    assign bad_out = state_q == WORK && (m_axis_tkeep != 8'hff || out_left_q == 0 ||
                     leaf_out_last != (out_left_q == OUT_GROUP_W'(8)));

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= IDLE;
            second_q <= 0;
            tag_q <= '0;
            fault_code_q <= ERR_NONE;
            in_left_q <= '0;
            out_left_q <= '0;
            in_total_q <= '0;
            out_total_q <= '0;
        end else if ((input_fire && bad_in) || (physical_out_fire && bad_out) ||
                     (leaf_rsp_fire && bad_rsp)) begin
            fault_code_q <= (input_fire && bad_in) ? ERR_M7_INPUT : ERR_M7_OUTPUT;
            state_q <= STOP;
        end else if (cancel_req || abort_commit_active || leaf_fault) begin
            state_q <= STOP;
        end else begin
            case (state_q)
                IDLE: if (work_req_valid && work_req_ready) begin
                    tag_q <= work_req_tag;
                    second_q <= 0;
                    in_left_q <= IN_GROUP_W'(U3_WORK0_TX_BYTES);
                    out_left_q <= OUT_GROUP_W'(U3_WORK0_RX_BYTES);
                    in_total_q <= '0;
                    out_total_q <= '0;
                    state_q <= REQUEST;
                end
                REQUEST: if (leaf_req_valid && leaf_ready) state_q <= WORK;
                WORK: begin
                    if (input_fire) begin
                        in_left_q <= in_left_q - IN_GROUP_W'(8);
                        in_total_q <= in_total_q + IN_GROUP_W'(8);
                    end
                    if (physical_out_fire) begin
                        out_left_q <= out_left_q - OUT_GROUP_W'(8);
                        out_total_q <= out_total_q + OUT_GROUP_W'(8);
                    end
                    if (local_retire) begin
                        if (second_q) state_q <= CLEAR_CACHE;
                        else begin
                            second_q <= 1;
                            in_left_q <= IN_GROUP_W'(U3_WORK1_TX_BYTES);
                            out_left_q <= OUT_GROUP_W'(U3_WORK1_RX_BYTES);
                            state_q <= REQUEST;
                        end
                    end
                end
                CLEAR_CACHE: if (leaf_quiet) state_q <= RESPONSE;
                RESPONSE: if (work_rsp_valid && work_rsp_ready) state_q <= IDLE;
                default: state_q <= STOP;
            endcase
        end
    end

    m7_projection_work #(.T5_PANEL_CACHE(1'b1)) work_leaf (
        .clk_compute, .rst_compute, .cancel(leaf_cancel), .abort_commit_active,
        .work_valid(leaf_req_valid), .work_ready(leaf_ready), .work_tag(leaf_work_tag),
        .work_m0(second_q ? U3_WORK1_M0 : U3_WORK0_M0),
        .work_n0(second_q ? U3_WORK1_N0 : U3_WORK0_N0),
        .work_m_valid(second_q ? 16'(U3_WORK1_MV) : 16'(U3_WORK0_MV)),
        .work_n_valid(second_q ? 16'(U3_WORK1_NV) : 16'(U3_WORK0_NV)),
        .work_k_total(second_q ? 16'(U3_WORK1_K) : 16'(U3_WORK0_K)),
        .s_axis_tvalid(s_axis_tvalid && state_q == WORK && in_left_q != 0 &&
                       !bad_in && !discard_input),
        .s_axis_tdata, .s_axis_tkeep, .s_axis_tlast(leaf_in_last), .s_axis_tready(leaf_in_ready),
        .m_axis_tvalid, .m_axis_tready, .m_axis_tdata, .m_axis_tkeep, .m_axis_tlast(leaf_out_last),
        .work_rsp_valid(leaf_rsp_valid), .work_rsp_ready(leaf_rsp_ready), .work_rsp_tag(leaf_rsp_tag),
        .work_rsp_bytes(leaf_rsp_bytes), .fault(leaf_fault), .fault_class(leaf_fault_class), .quiescent(leaf_quiet),
        .panel_cache_cmd(second_q ? 2'(U3_WORK1_CACHE_CMD) : 2'(U3_WORK0_CACHE_CMD)),
        .panel_job_gen, .panel_block_id(work_req_block_id[7:0]), .panel_shape_id(work_req_shape_id[7:0]),
        .panel_job_last(second_q ? 1'(U3_WORK1_JOB_LAST) : 1'(U3_WORK0_JOB_LAST)),
        .panel_retire_ok(local_retire), .panel_retire_tag(leaf_work_tag),
        .panel_invalidate(panel_invalidate || state_q == CLEAR_CACHE)
    );
endmodule
`default_nettype wire
