`default_nettype none
// Experimental two-bank feeder. Input loading and one-slice compute overlap.
module m7_projection_feed_overlap #(
    parameter integer MAX_TOTAL_K = 4096,
    parameter integer M_ROWS = p1006_reference_constants::TILE_M,
    parameter integer N_COLS = p1006_reference_constants::TILE_N,
    parameter bit T5_PANEL_CACHE = 1'b0,
    parameter bit WHOLE_WORK_K = 1'b0,
    parameter bit W4_COMPACT = 1'b0
) (
    input wire logic clk_compute, rst_compute, cancel,
    input wire logic work_valid, output logic work_ready,
    input wire logic [31:0] work_tag, work_m0, work_n0,
    input wire logic [15:0] work_m_valid, work_n_valid, work_k_total,
    input wire logic [1:0] panel_cache_cmd,
    input wire logic [63:0] panel_job_gen,
    input wire logic [7:0] panel_block_id, panel_shape_id,
    input wire logic panel_job_last,
    input wire logic panel_retire_ok,
    input wire logic [31:0] panel_retire_tag,
    input wire logic panel_invalidate,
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
    output logic [8*M_ROWS-1:0] mac_a,
    output logic [8*N_COLS-1:0] mac_b,
    input wire logic slice_rsp_valid, input wire logic [31:0] slice_rsp_tag,
    input wire logic [15:0] slice_rsp_slice_id, input wire logic slice_rsp_last_k,
    output logic slice_rsp_ready,
    output logic feed_done_valid, output logic [31:0] feed_done_tag,
    input wire logic feed_done_ready, output logic fault, quiescent
);
    import p1006_reference_constants::*;
    localparam integer BYTE_LANES = 8;
    localparam integer A_WORDS_PER_ROW = TILE_K / BYTE_LANES;
    localparam integer B_WORDS_PER_K = W4_COMPACT ? (N_COLS / 16) : (N_COLS / BYTE_LANES);
    localparam integer A_SEGMENT_BEATS = M_ROWS * A_WORDS_PER_ROW;
    localparam integer B_SEGMENT_BEATS = TILE_K * B_WORDS_PER_K;
    localparam integer MAX_SEGMENT_BEATS = (A_SEGMENT_BEATS > B_SEGMENT_BEATS) ? A_SEGMENT_BEATS : B_SEGMENT_BEATS;
    localparam integer WORD_W = (MAX_SEGMENT_BEATS < 2) ? 1 : $clog2(MAX_SEGMENT_BEATS);
    localparam logic [1:0] PANEL_BYPASS = 2'b00, PANEL_FILL = 2'b01, PANEL_HIT = 2'b10;
    localparam logic [15:0] SLICE_K = 16'(TILE_K);
    localparam logic [15:0] TWO_SLICES_K = SLICE_K + SLICE_K;
    localparam logic [1:0] SLOT_FREE = 2'd0, SLOT_FILL = 2'd1,
                           SLOT_READY = 2'd2, SLOT_COMPUTE = 2'd3;
    typedef enum logic [2:0] {F_IDLE, F_PARAM, F_A, F_B, F_DONE, F_STOP} fill_state_t;
    typedef enum logic [2:0] {C_IDLE, C_ISSUE, C_FEED, C_WAIT_RSP, C_DONE, C_STOP} compute_state_t;

    fill_state_t fill_state;
    compute_state_t compute_state;
    logic [1:0] slot0_q, slot1_q;
    logic [31:0] tag_q, m0_q, n0_q, compute_k0_q;
    logic [15:0] mv_q, nv_q, fill_remaining_k_q, compute_remaining_k_q;
    logic [15:0] fill_slice_q, compute_slice_q;
    logic [7:0] za_q;
    logic fill_last_q, compute_last_q;
    logic [WORD_W-1:0] word_q;
    logic [15:0] kv, reader_q;
    logic issue_slot, reader_start, retire_slice, local_last_fire;
    logic reset_done, active, axis_fire, bad_axis, bad_work, bad_work_base, bad_rsp, rsp_error_fire;
    logic reject_idle_work, stop_event, reader_drained, reader_last_fire;
    logic wr_a, wr_b, reader_rd_en;
    logic [5:0] rd_q;
    logic [M_ROWS*64-1:0] rd_a_words;
    localparam integer B_RAM_W = ((B_WORDS_PER_K * 64) < 128) ? 128 : (B_WORDS_PER_K * 64);
    logic [B_RAM_W-1:0] rd_b_words;
    logic compute_bank, fill_bank, fill_bank_available;
    logic panel_bad_desc, panel_static_hit;
    logic panel_invalidate_active, panel_invalidate_event;
    logic [1:0] panel_cmd_q;
    logic [63:0] panel_committed_gen_q;
    logic [7:0] panel_committed_block_q, panel_committed_shape_q;
    logic panel_committed_valid_q, panel_committed_za_valid_q;
    logic [31:0] panel_committed_m0_q;
    logic [15:0] panel_committed_mv_q, panel_committed_k_q;
    logic [7:0] panel_committed_za_q;
    logic panel_owner_valid_q, panel_owner_rsp_q, panel_owner_wait_retire_q, panel_owner_param_valid_q;
    logic panel_owner_fill_q, panel_owner_job_last_q;
    logic [31:0] panel_owner_tag_q, panel_owner_m0_q;
    logic [63:0] panel_owner_gen_q;
    logic [7:0] panel_owner_block_q, panel_owner_shape_q, panel_owner_za_q;
    logic [15:0] panel_owner_mv_q, panel_owner_k_q;
    logic panel_rsp_fire, panel_retire_match, panel_fill_publish;
    logic [8:0] panel_wr_addr, panel_rd_addr;
    logic [3:0] panel_wr_row;

    assign active = reset_done && !rst_compute && !cancel && !fault &&
                    fill_state != F_STOP && compute_state != C_STOP;
    assign panel_static_hit = panel_committed_valid_q && panel_committed_za_valid_q &&
        panel_committed_gen_q == panel_job_gen && panel_committed_block_q == panel_block_id &&
        panel_committed_shape_q == panel_shape_id && panel_committed_m0_q == work_m0 &&
        panel_committed_mv_q == work_m_valid && panel_committed_k_q == work_k_total;
    assign panel_bad_desc = M_ROWS != 16 || N_COLS != 16 ||
        (panel_cache_cmd != PANEL_FILL && panel_cache_cmd != PANEL_HIT) ||
        panel_job_gen == 0 || (panel_block_id != 8'd1 && panel_block_id != 8'd2) ||
        panel_shape_id != 8'd1 || (work_m0 != 0 && work_m0 != 16) ||
        work_n0 > 176 || (work_n0 % 16) != 0 || work_m_valid != 16 || work_n_valid != 16 ||
        ((panel_block_id == 8'd1) ? work_k_total != 2432 : work_k_total != 640) ||
        (panel_cache_cmd == PANEL_FILL && work_n0 != 0) ||
        (panel_cache_cmd == PANEL_HIT && work_n0 == 0) ||
        (panel_job_last != (work_m0 == 16 && work_n0 == 176)) ||
        (panel_cache_cmd == PANEL_HIT && !panel_static_hit);
    assign bad_work_base = (W4_COMPACT && (M_ROWS != 16 || N_COLS != 32)) ||
        work_m_valid == 0 || work_m_valid > M_ROWS ||
        work_n_valid == 0 || work_n_valid > N_COLS || work_k_total == 0 || work_k_total > MAX_TOTAL_K;
    assign bad_work = bad_work_base || (T5_PANEL_CACHE && panel_bad_desc);
    assign work_ready = active && fill_state == F_IDLE && compute_state == C_IDLE &&
        (!T5_PANEL_CACHE || (!panel_owner_valid_q && !panel_owner_wait_retire_q && !panel_invalidate));
    assign fill_bank = fill_slice_q[0];
    assign compute_bank = compute_slice_q[0];
    assign fill_bank_available = fill_bank ? (slot1_q == SLOT_FREE || slot1_q == SLOT_FILL) :
                                                    (slot0_q == SLOT_FREE || slot0_q == SLOT_FILL);
    assign s_axis_tready = reset_done && !rst_compute &&
        (cancel || fill_state == F_STOP || compute_state == C_STOP || fault ||
         (active && (fill_state == F_PARAM || ((fill_state == F_A || fill_state == F_B) && fill_bank_available))));
    assign axis_fire = s_axis_tvalid && s_axis_tready && active;
    assign bad_axis = s_axis_tkeep != {BYTE_LANES{1'b1}} ||
        (s_axis_tlast != (fill_state == F_B && word_q == B_SEGMENT_BEATS-1 && fill_last_q)) ||
        (fill_state == F_PARAM && s_axis_tdata[63:8] != 0) ||
        (T5_PANEL_CACHE && fill_state == F_PARAM && panel_cmd_q == PANEL_HIT &&
         s_axis_tdata[7:0] != panel_committed_za_q);
    assign wr_a = axis_fire && fill_state == F_A && !bad_axis && !rsp_error_fire && !stop_event;
    assign wr_b = axis_fire && fill_state == F_B && !bad_axis && !rsp_error_fire && !stop_event;
    assign issue_slot = active && compute_state == C_ISSUE && !stop_event &&
        (compute_bank ? slot1_q == SLOT_READY : slot0_q == SLOT_READY);
    assign tile_req_valid = issue_slot && (!WHOLE_WORK_K || compute_slice_q == 0);
    assign reader_start = (tile_req_valid && tile_req_ready) ||
                          (issue_slot && WHOLE_WORK_K && compute_slice_q != 0);
    assign tile_req_tag = tag_q;
    assign tile_req_slice_id = WHOLE_WORK_K ? 16'd0 : compute_slice_q;
    assign tile_req_first_k = compute_slice_q == 0;
    assign tile_req_last_k = WHOLE_WORK_K || compute_last_q;
    assign tile_req_m_valid = mv_q;
    assign tile_req_n_valid = nv_q;
    assign tile_req_k_valid = WHOLE_WORK_K ? compute_remaining_k_q : kv;
    assign tile_req_k0 = compute_k0_q;
    assign tile_req_batch = 0;
    assign tile_req_m0 = m0_q;
    assign tile_req_n0 = n0_q;
    assign tile_req_arith_cfg = 0;
    assign tile_req_a_signed = 0;
    assign tile_req_b_signed = 1;
    assign tile_req_za = za_q;
    assign tile_req_zb = 0;
    assign kv = compute_last_q ? compute_remaining_k_q : SLICE_K;
    assign mac_tag = tag_q;
    assign mac_slice_id = tile_req_slice_id;
    // K64 pages have disjoint local index bits, so no addition is required.
    assign mac_q = WHOLE_WORK_K ? {compute_slice_q[9:0], reader_q[5:0]} : reader_q;
    assign slice_rsp_ready = active && compute_state == C_WAIT_RSP && !(axis_fire && bad_axis);
    assign bad_rsp = slice_rsp_tag != tag_q || slice_rsp_slice_id != tile_req_slice_id ||
                     slice_rsp_last_k != tile_req_last_k;
    assign local_last_fire = WHOLE_WORK_K && !compute_last_q && reader_last_fire;
    assign retire_slice = (compute_state == C_FEED && local_last_fire && reader_drained) ||
                          (slice_rsp_valid && slice_rsp_ready);
    assign rsp_error_fire = slice_rsp_valid && slice_rsp_ready && bad_rsp;
    assign feed_done_valid = active && compute_state == C_DONE && !stop_event;
    assign feed_done_tag = tag_q;
    assign quiescent = reset_done && !rst_compute &&
        ((fill_state == F_IDLE && compute_state == C_IDLE) ||
         ((fill_state == F_STOP || compute_state == C_STOP) && reader_drained));
    // An idle work reject stops the controller and invalidates the cache.
    // It need not reach the active reader or the array MAC inputs in T5.
    assign reject_idle_work = work_valid && work_ready && bad_work;
    assign stop_event = cancel || fill_state == F_STOP || compute_state == C_STOP ||
        (!T5_PANEL_CACHE && reject_idle_work) ||
        (axis_fire && bad_axis) || rsp_error_fire || panel_invalidate_active;

    assign panel_invalidate_active = T5_PANEL_CACHE && panel_invalidate &&
        (fill_state != F_IDLE || compute_state != C_IDLE);
    assign panel_invalidate_event = T5_PANEL_CACHE && (panel_invalidate || fault || stop_event || reject_idle_work);
    assign panel_rsp_fire = feed_done_valid && feed_done_ready;
    assign panel_retire_match = panel_owner_valid_q && panel_retire_ok &&
        panel_retire_tag == panel_owner_tag_q && (panel_owner_rsp_q || panel_rsp_fire);
    assign panel_fill_publish = panel_retire_match && panel_owner_fill_q &&
        panel_owner_param_valid_q && !panel_owner_job_last_q;

    assign panel_wr_addr = {fill_slice_q[5:0], word_q[2:0]};
    assign panel_wr_row = word_q >> 3;
    assign panel_rd_addr = {compute_slice_q[5:0], rd_q[5:3]};

    generate if (T5_PANEL_CACHE) begin : t5_panel_storage
        m7_a_panel_cache #(.M_ROWS(M_ROWS), .PANEL_WORDS(304)) panel_ram (
            .clk(clk_compute), .wr_en(wr_a), .wr_row(panel_wr_row), .wr_addr(panel_wr_addr),
            .wr_data(s_axis_tdata), .rd_en(reader_rd_en), .rd_addr(panel_rd_addr), .rd_rows(rd_a_words)
        );
        m7_overlap_tile_ram #(.M_ROWS(M_ROWS), .N_COLS(N_COLS), .STORE_A(1'b0)) storage (
            .clk(clk_compute), .wr_a(1'b0), .wr_b(wr_b), .wr_bank(fill_bank), .wr_index(word_q),
            .wr_data(s_axis_tdata), .rd_en(reader_rd_en), .rd_bank(compute_bank), .rd_q(rd_q),
            .rd_a_words(), .rd_b_words(rd_b_words)
        );
    end else begin : t3_dual_page_storage
        m7_overlap_tile_ram #(.M_ROWS(M_ROWS), .N_COLS(N_COLS), .W4_COMPACT(W4_COMPACT)) storage (
            .clk(clk_compute), .wr_a(wr_a), .wr_b(wr_b), .wr_bank(fill_bank), .wr_index(word_q),
            .wr_data(s_axis_tdata), .rd_en(reader_rd_en), .rd_bank(compute_bank), .rd_q(rd_q),
            .rd_a_words(rd_a_words), .rd_b_words(rd_b_words)
        );
    end endgenerate
    operand_reader #(.M_ROWS(M_ROWS), .N_COLS(N_COLS), .W4_COMPACT(W4_COMPACT)) reader (.clk(clk_compute), .rst(rst_compute),
        .start(reader_start), .enable(active && compute_state == C_FEED),
        .stop(stop_event), .k_valid(kv), .m_valid(mv_q), .n_valid(nv_q),
        .rd_en(reader_rd_en), .rd_q(rd_q), .rd_a_words(rd_a_words),
        .rd_b_words(rd_b_words),
        .mac_valid(mac_valid), .mac_ready(mac_ready), .mac_q(reader_q), .mac_a(mac_a), .mac_b(mac_b),
        .last_fire(reader_last_fire), .drained(reader_drained));

    always_ff @(posedge clk_compute) begin
        if (rst_compute) reset_done <= 0;
        else reset_done <= 1;
    end

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            fill_state <= F_IDLE;
            compute_state <= C_IDLE;
            slot0_q <= SLOT_FREE;
            slot1_q <= SLOT_FREE;
            fault <= 0;
            tag_q <= 0;
            m0_q <= 0;
            n0_q <= 0;
            compute_k0_q <= 0;
            mv_q <= 0;
            nv_q <= 0;
            fill_remaining_k_q <= 0;
            compute_remaining_k_q <= 0;
            fill_slice_q <= 0;
            compute_slice_q <= 0;
            za_q <= 0;
            fill_last_q <= 0;
            compute_last_q <= 0;
            word_q <= 0;
        end else if (stop_event || reject_idle_work) begin
            fill_state <= F_STOP;
            compute_state <= C_STOP;
            slot0_q <= SLOT_FREE;
            slot1_q <= SLOT_FREE;
            if (!cancel && fill_state != F_STOP && compute_state != C_STOP) fault <= 1;
        end else begin
            if ((wr_a || (T5_PANEL_CACHE && panel_cmd_q == PANEL_HIT && wr_b)) &&
                (fill_bank ? slot1_q == SLOT_FREE : slot0_q == SLOT_FREE)) begin
                if (fill_bank) slot1_q <= SLOT_FILL;
                else slot0_q <= SLOT_FILL;
            end
            case (fill_state)
                F_IDLE: if (work_valid && work_ready) begin
                    tag_q <= work_tag;
                    m0_q <= work_m0;
                    n0_q <= work_n0;
                    mv_q <= work_m_valid;
                    nv_q <= work_n_valid;
                    fill_remaining_k_q <= work_k_total;
                    compute_remaining_k_q <= work_k_total;
                    fill_slice_q <= 0;
                    compute_slice_q <= 0;
                    compute_k0_q <= 0;
                    fill_last_q <= work_k_total <= SLICE_K;
                    compute_last_q <= work_k_total <= SLICE_K;
                    word_q <= 0;
                    fill_state <= F_PARAM;
                    compute_state <= C_ISSUE;
                end
                F_PARAM: if (axis_fire) begin
                    za_q <= s_axis_tdata[7:0];
                    word_q <= 0;
                    fill_state <= (T5_PANEL_CACHE && panel_cmd_q == PANEL_HIT) ? F_B : F_A;
                end
                F_A: if (axis_fire) begin
                    if (word_q == A_SEGMENT_BEATS-1) begin
                        word_q <= 0;
                        fill_state <= F_B;
                    end else word_q <= word_q + 1'b1;
                end
                F_B: if (axis_fire) begin
                    if (word_q == B_SEGMENT_BEATS-1) begin
                        word_q <= 0;
                        if (fill_bank) slot1_q <= SLOT_READY;
                        else slot0_q <= SLOT_READY;
                        if (fill_last_q) fill_state <= F_DONE;
                        else begin
                            fill_remaining_k_q <= fill_remaining_k_q - SLICE_K;
                            fill_last_q <= fill_remaining_k_q <= TWO_SLICES_K;
                            fill_slice_q <= fill_slice_q + 1'b1;
                            fill_state <= (T5_PANEL_CACHE && panel_cmd_q == PANEL_HIT) ? F_B : F_A;
                        end
                    end else word_q <= word_q + 1'b1;
                end
                default: ;
            endcase
            case (compute_state)
                C_ISSUE: if (reader_start) begin
                    if (compute_bank) slot1_q <= SLOT_COMPUTE;
                    else slot0_q <= SLOT_COMPUTE;
                    compute_state <= C_FEED;
                end
                C_FEED: if (reader_last_fire) begin
                    if (local_last_fire && !reader_drained) begin
                        fault <= 1'b1;
                        compute_state <= C_STOP;
                    end else compute_state <= C_WAIT_RSP;
                end
                C_DONE: if (feed_done_valid && feed_done_ready) begin
                    fill_state <= F_IDLE;
                    compute_state <= C_IDLE;
                end
                default: ;
            endcase
            if (retire_slice) begin
                if (compute_bank) slot1_q <= SLOT_FREE;
                else slot0_q <= SLOT_FREE;
                if (compute_last_q) compute_state <= C_DONE;
                else begin
                    compute_remaining_k_q <= compute_remaining_k_q - SLICE_K;
                    compute_last_q <= compute_remaining_k_q <= TWO_SLICES_K;
                    compute_k0_q <= compute_k0_q + {16'b0, SLICE_K};
                    compute_slice_q <= compute_slice_q + 1'b1;
                    compute_state <= C_ISSUE;
                end
            end
        end
    end

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            panel_cmd_q <= PANEL_BYPASS;
            panel_committed_valid_q <= 1'b0;
            panel_committed_za_valid_q <= 1'b0;
            panel_committed_gen_q <= '0;
            panel_committed_block_q <= '0;
            panel_committed_shape_q <= '0;
            panel_committed_m0_q <= '0;
            panel_committed_mv_q <= '0;
            panel_committed_k_q <= '0;
            panel_committed_za_q <= '0;
            panel_owner_valid_q <= 1'b0;
            panel_owner_rsp_q <= 1'b0;
            panel_owner_wait_retire_q <= 1'b0;
            panel_owner_param_valid_q <= 1'b0;
            panel_owner_fill_q <= 1'b0;
            panel_owner_job_last_q <= 1'b0;
            panel_owner_tag_q <= '0;
            panel_owner_m0_q <= '0;
            panel_owner_gen_q <= '0;
            panel_owner_block_q <= '0;
            panel_owner_shape_q <= '0;
            panel_owner_mv_q <= '0;
            panel_owner_k_q <= '0;
            panel_owner_za_q <= '0;
        end else if (T5_PANEL_CACHE && panel_invalidate_event) begin
            panel_committed_valid_q <= 1'b0;
            panel_committed_za_valid_q <= 1'b0;
            panel_owner_valid_q <= 1'b0;
            panel_owner_rsp_q <= 1'b0;
            panel_owner_wait_retire_q <= 1'b0;
            panel_owner_param_valid_q <= 1'b0;
        end else if (T5_PANEL_CACHE) begin
            if (work_valid && work_ready) begin
                panel_cmd_q <= panel_cache_cmd;
                panel_owner_valid_q <= 1'b1;
                panel_owner_rsp_q <= 1'b0;
                panel_owner_wait_retire_q <= 1'b0;
                panel_owner_param_valid_q <= 1'b0;
                panel_owner_fill_q <= panel_cache_cmd == PANEL_FILL;
                panel_owner_job_last_q <= panel_job_last;
                panel_owner_tag_q <= work_tag;
                panel_owner_m0_q <= work_m0;
                panel_owner_gen_q <= panel_job_gen;
                panel_owner_block_q <= panel_block_id;
                panel_owner_shape_q <= panel_shape_id;
                panel_owner_mv_q <= work_m_valid;
                panel_owner_k_q <= work_k_total;
                if (panel_cache_cmd == PANEL_FILL) begin
                    panel_committed_valid_q <= 1'b0;
                    panel_committed_za_valid_q <= 1'b0;
                end
            end
            if (axis_fire && fill_state == F_PARAM && !bad_axis) begin
                panel_owner_param_valid_q <= 1'b1;
                panel_owner_za_q <= s_axis_tdata[7:0];
            end
            if (panel_rsp_fire) begin
                panel_owner_rsp_q <= 1'b1;
                panel_owner_wait_retire_q <= 1'b1;
            end
            if (panel_retire_match) begin
                panel_owner_valid_q <= 1'b0;
                panel_owner_rsp_q <= 1'b0;
                panel_owner_wait_retire_q <= 1'b0;
                panel_owner_param_valid_q <= 1'b0;
                if (panel_owner_job_last_q) begin
                    panel_committed_valid_q <= 1'b0;
                    panel_committed_za_valid_q <= 1'b0;
                end else if (panel_fill_publish) begin
                    panel_committed_valid_q <= 1'b1;
                    panel_committed_za_valid_q <= 1'b1;
                    panel_committed_gen_q <= panel_owner_gen_q;
                    panel_committed_block_q <= panel_owner_block_q;
                    panel_committed_shape_q <= panel_owner_shape_q;
                    panel_committed_m0_q <= panel_owner_m0_q;
                    panel_committed_mv_q <= panel_owner_mv_q;
                    panel_committed_k_q <= panel_owner_k_q;
                    panel_committed_za_q <= panel_owner_za_q;
                end
            end
        end
    end
endmodule

// Each A row and the B array has two pages. The page bit is the address MSB,
// preserving the original in-page mapping while allowing opposite-page R/W.
module m7_overlap_tile_ram #(
    parameter integer M_ROWS = p1006_reference_constants::TILE_M,
    parameter integer N_COLS = p1006_reference_constants::TILE_N,
    parameter bit STORE_A = 1'b1,
    parameter bit W4_COMPACT = 1'b0,
    localparam integer B_GROUPS_PER_K = W4_COMPACT ? (N_COLS / 16) : (N_COLS / 8),
    localparam integer B_RAM_W = (B_GROUPS_PER_K * 64 < 128) ? 128 : B_GROUPS_PER_K * 64,
    localparam integer MAX_WR_BEATS = ((M_ROWS*p1006_reference_constants::TILE_K/8) >
        (B_GROUPS_PER_K*p1006_reference_constants::TILE_K)) ?
        (M_ROWS*p1006_reference_constants::TILE_K/8) : (B_GROUPS_PER_K*p1006_reference_constants::TILE_K),
    localparam integer WR_INDEX_W = $clog2(MAX_WR_BEATS)
) (
    input wire logic clk, wr_a, wr_b, wr_bank,
    input wire logic [WR_INDEX_W-1:0] wr_index,
    input wire logic [63:0] wr_data,
    input wire logic rd_en, rd_bank,
    input wire logic [5:0] rd_q,
    output logic [M_ROWS*64-1:0] rd_a_words,
    output logic [B_RAM_W-1:0] rd_b_words
);
    import p1006_reference_constants::*;
    localparam integer A_WORDS_PER_ROW = TILE_K / 8;
    // A compact W4 beat carries 16 columns; a W8 beat carries 8 columns.
    localparam integer B_WORDS_PER_K = B_GROUPS_PER_K;
    localparam integer B_INDEX_W = $clog2(TILE_K);
    logic [B_INDEX_W-1:0] b_wr_k_index;
    assign b_wr_k_index = wr_index / B_WORDS_PER_K;
    genvar g;
    generate if (STORE_A) begin: a_storage
    for (g=0; g<M_ROWS; g=g+1) begin: rows
        (* ram_style = "distributed" *) logic [63:0] mem [0:2*A_WORDS_PER_ROW-1];
        always_ff @(posedge clk) begin
            if (wr_a && wr_index / A_WORDS_PER_ROW == g)
                mem[{wr_bank, wr_index[$clog2(A_WORDS_PER_ROW)-1:0]}] <= wr_data;
            if (rd_en) rd_a_words[g*64 +: 64] <= mem[{rd_bank, rd_q[5:3]}];
        end
    end end endgenerate
    generate for (g=0; g<B_WORDS_PER_K; g=g+1) begin: b_groups
        (* ram_style = "block" *) logic [63:0] mem [0:2*TILE_K-1];
        always_ff @(posedge clk) begin
            if (wr_b && wr_index % B_WORDS_PER_K == g)
                mem[{wr_bank, b_wr_k_index}] <= wr_data;
            if (rd_en) rd_b_words[g*64 +: 64] <= mem[{rd_bank, rd_q}];
        end
    end endgenerate
    generate if (B_WORDS_PER_K * 64 < 128) begin: zero_b_groups
        always_ff @(posedge clk)
            if (rd_en) rd_b_words[B_WORDS_PER_K*64 +: 128-B_WORDS_PER_K*64] <= '0;
    end endgenerate
endmodule
`default_nettype wire
