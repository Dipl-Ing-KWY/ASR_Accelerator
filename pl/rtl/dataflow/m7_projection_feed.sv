`default_nettype none
// P1-006 reference feeder. One packet and one in-flight work; no result path.
module m7_projection_feed #(parameter integer MAX_TOTAL_K = 4096) (
    input wire logic clk_compute, rst_compute, cancel,
    input wire logic work_valid, output logic work_ready,
    input wire logic [31:0] work_tag, work_m0, work_n0,
    input wire logic [15:0] work_m_valid, work_n_valid, work_k_total,
    input wire logic s_axis_tvalid, input wire logic [63:0] s_axis_tdata,
    input wire logic [7:0] s_axis_tkeep, input wire logic s_axis_tlast,
    output logic s_axis_tready,
    output logic tile_req_valid, input wire logic tile_req_ready,
    output logic [31:0] tile_req_tag, output logic [15:0] tile_req_slice_id,
    output logic tile_req_first_k, tile_req_last_k,
    output logic [15:0] tile_req_m_valid, tile_req_n_valid, tile_req_k_valid,
    output logic [31:0] tile_req_k0, tile_req_batch, tile_req_m0, tile_req_n0, tile_req_arith_cfg,
    output logic tile_req_a_signed, tile_req_b_signed, output logic [7:0] tile_req_za, tile_req_zb,
    output logic mac_valid, input wire logic mac_ready,
    output logic [31:0] mac_tag, output logic [15:0] mac_slice_id, mac_q,
    output logic [8*p1006_reference_constants::TILE_M-1:0] mac_a,
    output logic [8*p1006_reference_constants::TILE_N-1:0] mac_b,
    input wire logic slice_rsp_valid, input wire logic [31:0] slice_rsp_tag,
    input wire logic [15:0] slice_rsp_slice_id, input wire logic slice_rsp_last_k,
    output logic slice_rsp_ready,
    output logic feed_done_valid, output logic [31:0] feed_done_tag,
    input wire logic feed_done_ready, output logic fault, quiescent
);
    import p1006_reference_constants::*;
    localparam logic [15:0] SLICE_K = 16'(TILE_K);
    localparam logic [15:0] TWO_SLICES_K = SLICE_K + SLICE_K;
    typedef enum logic [3:0] {IDLE, PARAM, LOAD_A, LOAD_B, ISSUE, FEED, WAIT_RSP, DONE, STOP} state_t;
    state_t state;
    logic [31:0] tag_q, m0_q, n0_q, k0_q;
    logic [15:0] mv_q, nv_q, remaining_k_q, slice_q;
    logic [7:0] za_q;
    localparam integer A_WORDS = TILE_M * TILE_K / 8;
    localparam integer B_WORDS = TILE_N * TILE_K / 8;
    localparam integer WORD_W = $clog2((A_WORDS > B_WORDS) ? A_WORDS : B_WORDS);
    localparam integer Q_W = $clog2(TILE_K);
    logic [WORD_W-1:0] word_q;
    logic [15:0] kv;
    logic last_slice, active, axis_fire, bad_axis, bad_work, bad_rsp;
    logic wr_a, wr_b, rd_issue, reader_drained, reader_last_fire;
    logic [Q_W-1:0] rd_q;
    logic [TILE_M*64-1:0] rd_a_words;
    logic [127:0] rd_b_words;
    logic reset_done, stop_event;
    assign active = reset_done && !rst_compute && !cancel && !fault && state != STOP;
    assign bad_work = work_m_valid == 0 || work_m_valid > TILE_M ||
        work_n_valid == 0 || work_n_valid > TILE_N || work_k_total == 0 || work_k_total > MAX_TOTAL_K;
    assign kv = last_slice ? remaining_k_q : SLICE_K;
    assign work_ready = active && state == IDLE;
    assign s_axis_tready = reset_done && !rst_compute && (cancel || state == STOP || fault ||
        (active && (state == PARAM || state == LOAD_A || state == LOAD_B)));
    assign axis_fire = s_axis_tvalid && s_axis_tready && active;
    assign bad_axis = s_axis_tkeep != {AXIS_BYTES{1'b1}} ||
        (s_axis_tlast != (state == LOAD_B && word_q == B_WORDS-1 && last_slice)) ||
        (state == PARAM && s_axis_tdata[63:8] != 0);
    assign wr_a = axis_fire && state == LOAD_A && !bad_axis;
    assign wr_b = axis_fire && state == LOAD_B && !bad_axis;
    assign tile_req_valid = active && state == ISSUE;
    assign tile_req_tag = tag_q;
    assign tile_req_slice_id = slice_q;
    assign tile_req_first_k = slice_q == 0;
    assign tile_req_last_k = last_slice;
    assign tile_req_m_valid = mv_q;
    assign tile_req_n_valid = nv_q;
    assign tile_req_k_valid = kv;
    assign tile_req_k0 = k0_q;
    assign tile_req_batch = 0;
    assign tile_req_m0 = m0_q;
    assign tile_req_n0 = n0_q;
    assign tile_req_arith_cfg = 0;
    assign tile_req_a_signed = 0;
    assign tile_req_b_signed = 1;
    assign tile_req_za = za_q;
    assign tile_req_zb = 0;
    assign mac_tag = tag_q;
    assign mac_slice_id = slice_q;
    assign slice_rsp_ready = active && state == WAIT_RSP;
    assign bad_rsp = slice_rsp_tag != tag_q || slice_rsp_slice_id != slice_q || slice_rsp_last_k != last_slice;
    assign feed_done_valid = active && state == DONE;
    assign feed_done_tag = tag_q;
    assign quiescent = reset_done && !rst_compute &&
        ((state == IDLE) || (state == STOP && reader_drained));
    assign stop_event = cancel || state == STOP ||
        (state == IDLE && work_valid && work_ready && bad_work) ||
        (axis_fire && bad_axis) || (slice_rsp_valid && slice_rsp_ready && bad_rsp);
    tile_ram storage (.clk(clk_compute), .wr_a(wr_a), .wr_b(wr_b), .wr_index(word_q),
        .wr_data(s_axis_tdata), .rd_en(rd_issue), .rd_q(rd_q),
        .rd_a_words(rd_a_words), .rd_b_words(rd_b_words));
    operand_reader reader (.clk(clk_compute), .rst(rst_compute),
        .start(tile_req_valid && tile_req_ready), .enable(active && state == FEED),
        .stop(stop_event), .k_valid(kv), .m_valid(mv_q), .n_valid(nv_q),
        .rd_en(rd_issue), .rd_q(rd_q), .rd_a_words(rd_a_words), .rd_b_words(rd_b_words),
        .mac_valid(mac_valid), .mac_ready(mac_ready), .mac_q(mac_q), .mac_a(mac_a), .mac_b(mac_b),
        .last_fire(reader_last_fire), .drained(reader_drained));
    always_ff @(posedge clk_compute) begin
        if (rst_compute) reset_done <= 0;
        else reset_done <= 1;
    end
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state <= IDLE;
            fault <= 0;
            tag_q <= 0;
            m0_q <= 0;
            n0_q <= 0;
            k0_q <= 0;
            mv_q <= 0;
            nv_q <= 0;
            remaining_k_q <= 0;
            last_slice <= 1'b0;
            slice_q <= 0;
            za_q <= 0;
            word_q <= 0;
        end else if (stop_event) begin
            state <= STOP;
            if (!cancel && state != STOP) fault <= 1;
        end else begin
            case (state)
                IDLE: if (work_valid && work_ready) begin
                    tag_q <= work_tag;
                    m0_q <= work_m0;
                    n0_q <= work_n0;
                    mv_q <= work_m_valid;
                    nv_q <= work_n_valid;
                    remaining_k_q <= work_k_total;
                    last_slice <= work_k_total <= SLICE_K;
                    k0_q <= 0;
                    slice_q <= 0;
                    word_q <= 0;
                    state <= PARAM;
                end
                PARAM: if (axis_fire) begin
                    za_q <= s_axis_tdata[7:0];
                    word_q <= 0;
                    state <= LOAD_A;
                end
                LOAD_A: if (axis_fire) begin
                    if (word_q == A_WORDS-1) begin
                        word_q <= 0;
                        state <= LOAD_B;
                    end else begin
                        word_q <= word_q + 1'b1;
                    end
                end
                LOAD_B: if (axis_fire) begin
                    if (word_q == B_WORDS-1) begin
                        word_q <= 0;
                        state <= ISSUE;
                    end else begin
                        word_q <= word_q + 1'b1;
                    end
                end
                ISSUE: if (tile_req_valid && tile_req_ready) begin
                    state <= FEED;
                end
                FEED: if (reader_last_fire) begin
                    state <= WAIT_RSP;
                end
                WAIT_RSP: if (slice_rsp_valid && slice_rsp_ready) begin
                    if (last_slice) begin
                        state <= DONE;
                    end else begin
                        // Precompute the next slice boundary before the A/B load phase.
                        remaining_k_q <= remaining_k_q - SLICE_K;
                        last_slice <= remaining_k_q <= TWO_SLICES_K;
                        k0_q <= k0_q + {16'b0, SLICE_K};
                        slice_q <= slice_q + 1'b1;
                        state <= LOAD_A;
                    end
                end
                DONE: if (feed_done_valid && feed_done_ready) begin
                    state <= IDLE;
                end
                default: ;
            endcase
        end
    end
endmodule
`default_nettype wire



