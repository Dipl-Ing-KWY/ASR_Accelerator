`default_nettype none
// One fixed P1-006 work, including the real M8 and 64-bit S2MM output.
module m7_projection_work #(
    parameter integer MAX_TOTAL_K = 4096,
    parameter bit OVERLAP_LOAD = 1'b0,
    parameter bit MAC_PIPELINE = 1'b0,
    parameter bit BROADCAST_OPERANDS = 1'b0,
    parameter bit T5_PANEL_CACHE = 1'b0,
    parameter bit CONTINUOUS_K = 1'b0,
    parameter bit W4_COMPACT = 1'b0
) (
    input wire logic clk_compute, rst_compute, cancel, abort_commit_active,
    input wire logic work_valid, output logic work_ready,
    input wire logic [31:0] work_tag, work_m0, work_n0,
    input wire logic [15:0] work_m_valid, work_n_valid, work_k_total,
    input wire logic s_axis_tvalid, input wire logic [63:0] s_axis_tdata,
    input wire logic [7:0] s_axis_tkeep, input wire logic s_axis_tlast,
    output logic s_axis_tready,
    output logic m_axis_tvalid, input wire logic m_axis_tready,
    output logic [63:0] m_axis_tdata, output logic [7:0] m_axis_tkeep,
    output logic m_axis_tlast,
    output logic work_rsp_valid, input wire logic work_rsp_ready,
    output logic [31:0] work_rsp_tag,
    output logic [$clog2(p1006_reference_constants::TILE_M*p1006_reference_constants::TILE_N*4+1)-1:0] work_rsp_bytes,
    output logic fault, quiescent,
    output logic [1:0] fault_class,
    input wire logic [1:0] panel_cache_cmd,
    input wire logic [63:0] panel_job_gen,
    input wire logic [7:0] panel_block_id, panel_shape_id,
    input wire logic panel_job_last, panel_retire_ok, panel_invalidate,
    input wire logic [31:0] panel_retire_tag
);
    import p1006_reference_constants::*;
    localparam bit WHOLE_WORK_K = CONTINUOUS_K && !W4_COMPACT && (OVERLAP_LOAD || T5_PANEL_CACHE);
    logic tile_req_valid, tile_req_ready, tile_req_first_k, tile_req_last_k;
    logic [31:0] tile_req_tag, tile_req_k0, tile_req_batch, tile_req_m0, tile_req_n0, tile_req_arith_cfg;
    logic [15:0] tile_req_slice_id, tile_req_m_valid, tile_req_n_valid, tile_req_k_valid;
    logic tile_req_a_signed, tile_req_b_signed;
    logic [7:0] tile_req_za, tile_req_zb;
    logic mac_valid, mac_ready;
    logic [31:0] mac_tag;
    logic [15:0] mac_slice_id, mac_q;
    logic [8*TILE_M-1:0] mac_a;
    logic [8*TILE_N-1:0] mac_b;
    logic result_valid, result_ready, result_last;
    logic [31:0] result_tag;
    logic [15:0] result_row, result_col;
    logic signed [31:0] result_value;
    logic slice_rsp_valid, slice_rsp_ready, slice_rsp_last_k;
    logic [31:0] slice_rsp_tag;
    logic [15:0] slice_rsp_slice_id;
    logic m8_tile_ready, m8_rsp_valid, m8_rsp_ready;
    logic feed_done_valid, feed_done_ready;
    logic [31:0] feed_done_tag;
    logic feed_fault, store_fault, tx_fault, m8_fault;
    logic feed_quiet, store_quiet, tx_quiet, m8_quiet;
    logic cancel_all, final_slice, rsp_gate, seam_fault;
    logic store_start, store_start_ready, all_results_received, all_results_ready;
    logic tx_start, tx_start_ready, tx_started, tx_done, tx_complete;
    logic rd_en, rd_valid;
    logic [$clog2((TILE_M*TILE_N+1)/2)-1:0] rd_pair_addr;
    logic [63:0] rd_data;
    logic [$clog2(TILE_M*TILE_N+1)-1:0] result_words;

    assign fault = feed_fault || store_fault || tx_fault || m8_fault || seam_fault;
    // Values match the high byte of the M6 input/compute/output classes.
    assign fault_class = feed_fault ? 2'd1 : (m8_fault || seam_fault) ? 2'd2 :
                         (store_fault || tx_fault) ? 2'd3 : 2'd0;
    assign cancel_all = cancel || fault;
    assign quiescent = feed_quiet && store_quiet && tx_quiet && m8_quiet;

    // Arm the store on the same edge that both feeder and engine accept the last slice.
    assign tile_req_ready = m8_tile_ready && (!tile_req_last_k || store_start_ready);
    assign store_start = tile_req_valid && tile_req_ready && tile_req_last_k;
    assign rsp_gate = !final_slice || all_results_ready;
    assign slice_rsp_valid = m8_rsp_valid && rsp_gate;
    assign m8_rsp_ready = slice_rsp_ready && rsp_gate;

    assign tx_start = feed_done_valid && !tx_started && !cancel_all;
    assign work_rsp_valid = feed_done_valid && tx_complete && !cancel_all;
    assign work_rsp_tag = feed_done_tag;
    assign feed_done_ready = work_rsp_valid && work_rsp_ready;

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            final_slice <= 1'b0;
            seam_fault <= 1'b0;
            tx_started <= 1'b0;
            tx_complete <= 1'b0;
        end else if (cancel_all) begin
            final_slice <= 1'b0;
            tx_started <= 1'b0;
            tx_complete <= 1'b0;
        end else begin
            if (store_start) final_slice <= 1'b1;
            if (m8_rsp_valid && m8_rsp_ready) final_slice <= 1'b0;
            if (m8_rsp_valid && final_slice && !all_results_received) seam_fault <= 1'b1;
            if (result_valid && !final_slice) seam_fault <= 1'b1;
            if (tx_start && tx_start_ready) tx_started <= 1'b1;
            if (tx_done) tx_complete <= 1'b1;
            if (feed_done_ready) begin
                tx_started <= 1'b0;
                tx_complete <= 1'b0;
            end
        end
    end

    generate if (OVERLAP_LOAD || T5_PANEL_CACHE || W4_COMPACT) begin : parallel_feed
        m7_projection_feed_overlap #(.MAX_TOTAL_K(MAX_TOTAL_K), .M_ROWS(TILE_M), .N_COLS(TILE_N),
                                     .T5_PANEL_CACHE(T5_PANEL_CACHE), .WHOLE_WORK_K(WHOLE_WORK_K),
                                     .W4_COMPACT(W4_COMPACT)) feed (
            .cancel(cancel_all), .fault(feed_fault), .quiescent(feed_quiet), .*
        );
    end else begin : serial_feed
        m7_projection_feed #(.MAX_TOTAL_K(MAX_TOTAL_K)) feed (
            .cancel(cancel_all), .fault(feed_fault), .quiescent(feed_quiet), .*
        );
    end endgenerate

    compute_engine_top #(.M_ROWS(TILE_M), .N_COLS(TILE_N), .MAX_SLICE_K(WHOLE_WORK_K ? MAX_TOTAL_K : TILE_K),
                         .MAX_TOTAL_K(MAX_TOTAL_K), .DSP_MAPPING("yes"),
                         .DSP_ROWS((TILE_M == 16) ? 12 : -1), .MAC_PIPELINE(MAC_PIPELINE || W4_COMPACT),
                         .BROADCAST_OPERANDS(BROADCAST_OPERANDS || W4_COMPACT),
                         .WEIGHT_MODE(W4_COMPACT ? 2 : 0), .W4_EXTRA_PIPELINE(W4_COMPACT),
                         .W4_TILE_PIPELINE(W4_COMPACT)) compute (
        .cancel(cancel_all), .fault(m8_fault), .quiescent(m8_quiet),
        .tile_req_valid(tile_req_valid && (!tile_req_last_k || store_start_ready)),
        .tile_req_ready(m8_tile_ready), .slice_rsp_valid(m8_rsp_valid), .slice_rsp_ready(m8_rsp_ready),
        .accepted_count(), .committed_count(), .*
    );

    result_store store (
        .cancel(cancel_all), .fault(store_fault), .quiescent(store_quiet),
        .start_valid(store_start), .start_ready(store_start_ready), .start_tag(tile_req_tag),
        .start_m_valid(tile_req_m_valid), .start_n_valid(tile_req_n_valid),
        .result_value($unsigned(result_value)), .release_work(feed_done_ready), .*
    );

    axis_tx_packer packer (
        .cancel(cancel_all || abort_commit_active), .fault(tx_fault), .quiescent(tx_quiet),
        .start_valid(tx_start), .start_ready(tx_start_ready), .start_words(result_words),
        .tx_bytes(work_rsp_bytes), .*
    );
endmodule
`default_nettype wire
