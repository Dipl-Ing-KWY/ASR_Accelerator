`default_nettype none

// Offline U4 N-major group feeder. The trusted request selects a fixed group;
// the AXIS header is independently checked before any payload write is issued.
module m7_u4_ab_group_feed (
    input wire logic clk_compute,
    input wire logic rst_compute,
    input wire logic cancel,
    input wire logic group_valid,
    output logic group_ready,
    input wire logic [31:0] group_selector,
    input wire logic [63:0] group_generation,
    output logic group_done,
    input wire logic group_ack,
    output logic fault,
    input wire logic s_axis_tvalid,
    input wire logic [63:0] s_axis_tdata,
    input wire logic [7:0] s_axis_tkeep,
    input wire logic s_axis_tlast,
    output logic s_axis_tready,
    output logic tile_valid,
    input wire logic tile_ready,
    output logic tile_m,
    output logic [3:0] tile_n,
    output logic [15:0] tile_k,
    output logic [7:0] tile_za,
    output logic mac_valid,
    input wire logic mac_ready,
    output logic [15:0] mac_q,
    output logic [127:0] mac_a,
    output logic [127:0] mac_b,
    input wire logic tile_retire
);
    import m7_u4_ab_group_pkg::*;

    localparam integer A_WORDS_MAX = 608;
    localparam integer B_DEPTH = 2432;

    typedef enum logic [3:0] {
        ST_IDLE, ST_HEADER, ST_LOAD_A, ST_LOAD_B, ST_TILE,
        ST_STREAM, ST_DRAIN, ST_RETIRE, ST_DONE, ST_STOP
    } state_t;

    state_t state_q;
    logic [31:0] selector_q;
    logic [63:0] generation_q;
    logic [7:0] projection_q, za_q, saved_za_q;
    logic [15:0] k_q, first_n_q;
    logic second_group_q, saved_valid_q;
    logic [7:0] saved_projection_q;
    logic [15:0] saved_k_q;
    logic [63:0] saved_generation_q;
    logic [1:0] header_beat_q;
    logic [63:0] header0_q, header1_q;
    logic [31:0] header2_lo_q, payload_bytes_q;
    logic [31:0] payload_total_beats_q, payload_seen_q;
    logic [15:0] panel_beat_q;
    logic [2:0] b_panel_q;
    logic a_panel_q;
    logic [3:0] a_row_q;
    logic [8:0] a_word_q;
    logic tile_m_q;
    logic [15:0] issue_q;
    logic [15:0] pending_q;
    logic [2:0] pending_lane_q;
    logic read_pending_q, mac_valid_q;
    logic [15:0] mac_q_q;
    logic [127:0] mac_a_q, mac_b_q;

    u4_group_t request_desc, active_desc;
    logic input_fire, header_bad, active_bad, dirty_axis, protocol_error;
    logic a_wr_en, a_rd_en, b_wr_en, b_rd_en;
    logic [3:0] a_wr_row;
    logic [9:0] a_wr_addr, a_rd_addr;
    logic [63:0] a_wr_data;
    logic [11:0] b_wr_addr, b_rd_addr;
    logic b_wr_half;
    logic [63:0] b_wr_data;
    logic [1023:0] a_rows;
    logic [127:0] b_vector;
    logic pop_mac, capture_read, issue_read;
    logic [1:0] response_credits;
    logic [127:0] assembled_a;
    logic [15:0] panel_words_per_row;
    logic [15:0] panel_beats_total;
    logic [31:0] expected_payload_bytes;
    logic header_fields_match;

    assign request_desc = u4_group(group_selector);
    assign active_desc = u4_group(selector_q);
    assign group_ready = (state_q == ST_IDLE) && !fault && !cancel && !rst_compute;
    assign group_done = (state_q == ST_DONE) && !fault && !cancel && !rst_compute &&
                        !s_axis_tvalid;
    assign tile_valid = (state_q == ST_TILE) && !fault && !cancel && !rst_compute;
    assign tile_m = tile_m_q;
    assign tile_n = first_n_q[3:0] + {1'b0,b_panel_q};
    assign tile_k = k_q;
    assign tile_za = za_q;
    assign mac_valid = mac_valid_q && !fault && !cancel && !rst_compute;
    assign mac_q = mac_q_q;
    assign mac_a = mac_a_q;
    assign mac_b = mac_b_q;
    assign pop_mac = mac_valid && mac_ready;

    assign panel_words_per_row = k_q >> 3;
    assign panel_beats_total = k_q << 1;
    assign expected_payload_bytes = active_desc.payload_bytes;

    // Backpressure between B panels. Once stopped, drain AXIS without touching
    // RAM; only reset after the transport owner proves stop can reopen intake.
    assign s_axis_tready = !rst_compute && (cancel || state_q == ST_STOP ||
                           state_q == ST_DONE || state_q == ST_HEADER ||
                           state_q == ST_LOAD_A || state_q == ST_LOAD_B);
    assign input_fire = s_axis_tvalid && s_axis_tready;
    assign dirty_axis = input_fire && state_q == ST_DONE;

    always @* begin
        header_fields_match = 1'b0;
        if (state_q == ST_HEADER && header_beat_q == 2'd3) begin
            header_fields_match =
                (header0_q[31:0] == U4_MAGIC) &&
                (header0_q[39:32] == U4_VERSION[7:0]) &&
                (header0_q[47:40] == active_desc.projection) &&
                (header0_q[55:48] == {7'd0,active_desc.second_group}) &&
                (header1_q[15:0] == active_desc.k) &&
                (header1_q[31:16] == active_desc.first_n) &&
                (header1_q[47:32] == 16'd6) &&
                (header1_q[63:48] == {15'd0,~active_desc.second_group}) &&
                (header2_lo_q == selector_q) &&
                (s_axis_tdata[31:0] == generation_q[31:0]) &&
                (s_axis_tdata[63:32] == generation_q[63:32]) &&
                (payload_bytes_q == expected_payload_bytes) &&
                (generation_q != 64'd0);
            if (active_desc.second_group) begin
                header_fields_match = header_fields_match && saved_valid_q &&
                    (saved_generation_q == generation_q) &&
                    (saved_projection_q == active_desc.projection) &&
                    (saved_k_q == active_desc.k) && (saved_za_q == za_q);
            end else begin
                header_fields_match = header_fields_match && !saved_valid_q;
            end
        end
    end

    assign header_bad = input_fire && (state_q == ST_HEADER) &&
                        ((s_axis_tkeep != 8'hff) || s_axis_tlast ||
                         ((header_beat_q == 2'd3) && !header_fields_match));
    assign active_bad = input_fire &&
                        (((state_q == ST_LOAD_A) || (state_q == ST_LOAD_B)) &&
                         ((s_axis_tkeep != 8'hff) ||
                          (s_axis_tlast != (payload_seen_q + 1'b1 == payload_total_beats_q))));

    assign protocol_error = state_q != ST_STOP && (header_bad || active_bad || dirty_axis ||
                            (group_valid && group_ready &&
                             (!request_desc.valid || group_generation == 64'd0 ||
                              (request_desc.second_group != saved_valid_q))) ||
                            (group_ack && state_q != ST_DONE) ||
                            (tile_retire && state_q != ST_RETIRE));

    // A uses the established 16-bank synchronous row cache. Each row has
    // adjacent K words, with the second M panel starting at K/8 words.
    always @* begin
        a_wr_en = 1'b0;
        a_wr_row = '0;
        a_wr_addr = '0;
        a_wr_data = s_axis_tdata;
        if (input_fire && state_q == ST_LOAD_A && !protocol_error && !cancel) begin
            a_wr_en = 1'b1;
            a_wr_row = a_row_q;
            a_wr_addr = a_word_q + (a_panel_q ? panel_words_per_row : 16'd0);
        end
        a_rd_en = issue_read;
        a_rd_addr = (tile_m_q ? panel_words_per_row : 0) + (issue_q >> 3);
    end

    // Each two adjacent incoming beats form one K row of sixteen weights.
    always @* begin
        b_wr_en = 1'b0;
        b_wr_half = panel_beat_q[0];
        b_wr_addr = panel_beat_q >> 1;
        b_wr_data = s_axis_tdata;
        b_rd_en = issue_read;
        b_rd_addr = issue_q[11:0];
        if (input_fire && state_q == ST_LOAD_B && !protocol_error && !cancel)
            b_wr_en = 1'b1;
    end

    always @* begin
        assembled_a = '0;
        for (integer row=0; row<16; row=row+1)
            assembled_a[row*8 +: 8] = a_rows[row*64 + pending_lane_q*8 +: 8];
    end

    assign response_credits = {1'b0,mac_valid_q} + {1'b0,read_pending_q} - {1'b0,pop_mac};
    assign capture_read = read_pending_q && (!mac_valid_q || pop_mac);
    assign issue_read = (state_q == ST_STREAM) && (issue_q < k_q) &&
                        (response_credits < 2) && !protocol_error && !cancel && !rst_compute;

    m7_a_panel_cache #(.M_ROWS(16), .PANEL_WORDS(A_WORDS_MAX)) a_panel_cache (
        .clk(clk_compute), .wr_en(a_wr_en), .wr_row(a_wr_row), .wr_addr(a_wr_addr),
        .wr_data(a_wr_data), .rd_en(a_rd_en), .rd_addr(a_rd_addr), .rd_rows(a_rows)
    );

    for (genvar half=0; half<2; half=half+1) begin : b_half_bank
        (* ram_style = "block" *) logic [63:0] mem [0:B_DEPTH-1];
        always_ff @(posedge clk_compute) begin
            if (b_wr_en && b_wr_half == half)
                mem[b_wr_addr] <= b_wr_data;
            if (b_rd_en)
                b_vector[half*64 +: 64] <= mem[b_rd_addr];
        end
    end

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= ST_IDLE;
            selector_q <= '0;
            generation_q <= '0;
            projection_q <= '0;
            za_q <= '0;
            k_q <= '0;
            first_n_q <= '0;
            second_group_q <= 1'b0;
            saved_valid_q <= 1'b0;
            saved_projection_q <= '0;
            saved_k_q <= '0;
            saved_generation_q <= '0;
            saved_za_q <= '0;
            header_beat_q <= '0;
            header0_q <= '0;
            header1_q <= '0;
            header2_lo_q <= '0;
            payload_bytes_q <= '0;
            payload_total_beats_q <= '0;
            payload_seen_q <= '0;
            panel_beat_q <= '0;
            b_panel_q <= '0;
            a_panel_q <= 1'b0;
            a_row_q <= '0;
            a_word_q <= '0;
            tile_m_q <= 1'b0;
            issue_q <= '0;
            pending_q <= '0;
            pending_lane_q <= '0;
            read_pending_q <= 1'b0;
            mac_valid_q <= 1'b0;
            mac_q_q <= '0;
            mac_a_q <= '0;
            mac_b_q <= '0;
            fault <= 1'b0;
        end else if (protocol_error || cancel) begin
            state_q <= ST_STOP;
            saved_valid_q <= 1'b0;
            read_pending_q <= 1'b0;
            mac_valid_q <= 1'b0;
            if (protocol_error)
                fault <= 1'b1;
        end else if (state_q != ST_STOP) begin
            if (capture_read) begin
                mac_valid_q <= 1'b1;
                mac_q_q <= pending_q;
                mac_a_q <= assembled_a;
                mac_b_q <= b_vector;
            end else if (pop_mac) begin
                mac_valid_q <= 1'b0;
            end
            if (issue_read) begin
                read_pending_q <= 1'b1;
                pending_q <= issue_q;
                pending_lane_q <= issue_q[2:0];
                issue_q <= issue_q + 1'b1;
            end else if (capture_read) begin
                read_pending_q <= 1'b0;
            end

            if (pop_mac && mac_q_q == k_q - 1'b1)
                state_q <= ST_DRAIN;

            if (input_fire) begin
                if (state_q == ST_HEADER) begin
                    case (header_beat_q)
                        2'd0: begin
                            header0_q <= s_axis_tdata;
                            za_q <= s_axis_tdata[63:56];
                        end
                        2'd1: header1_q <= s_axis_tdata;
                        2'd2: begin
                            header2_lo_q <= s_axis_tdata[31:0];
                            payload_bytes_q <= s_axis_tdata[63:32];
                        end
                        default: begin
                            payload_total_beats_q <= active_desc.payload_bytes >> 3;
                            payload_seen_q <= '0;
                            panel_beat_q <= '0;
                            b_panel_q <= '0;
                            a_panel_q <= 1'b0;
                            a_row_q <= '0;
                            a_word_q <= '0;
                            tile_m_q <= 1'b0;
                            if (active_desc.second_group)
                                state_q <= ST_LOAD_B;
                            else
                                state_q <= ST_LOAD_A;
                        end
                    endcase
                    if (header_beat_q != 2'd3)
                        header_beat_q <= header_beat_q + 1'b1;
                end else if (state_q == ST_LOAD_A || state_q == ST_LOAD_B) begin
                    payload_seen_q <= payload_seen_q + 1'b1;
                    if (state_q == ST_LOAD_A) begin
                        if (a_word_q + 1'b1 == panel_words_per_row) begin
                            a_word_q <= '0;
                            if (a_row_q != 4'd15)
                                a_row_q <= a_row_q + 1'b1;
                        end else begin
                            a_word_q <= a_word_q + 1'b1;
                        end
                        if (panel_beat_q + 1'b1 == panel_beats_total) begin
                            panel_beat_q <= '0;
                            a_row_q <= '0;
                            a_word_q <= '0;
                            if (a_panel_q)
                                state_q <= ST_LOAD_B;
                            else
                                a_panel_q <= 1'b1;
                        end else begin
                            panel_beat_q <= panel_beat_q + 1'b1;
                        end
                    end else begin
                        if (panel_beat_q + 1'b1 == panel_beats_total) begin
                            panel_beat_q <= '0;
                            state_q <= ST_TILE;
                            tile_m_q <= 1'b0;
                        end else begin
                            panel_beat_q <= panel_beat_q + 1'b1;
                        end
                    end
                end
            end

            case (state_q)
                ST_IDLE: if (group_valid && group_ready) begin
                    selector_q <= group_selector;
                    generation_q <= group_generation;
                    projection_q <= request_desc.projection;
                    second_group_q <= request_desc.second_group;
                    k_q <= request_desc.k;
                    first_n_q <= request_desc.first_n;
                    za_q <= '0;
                    header_beat_q <= '0;
                    header0_q <= '0;
                    header1_q <= '0;
                    header2_lo_q <= '0;
                    payload_bytes_q <= '0;
                    state_q <= ST_HEADER;
                end
                ST_TILE: if (tile_valid && tile_ready) begin
                    issue_q <= '0;
                    read_pending_q <= 1'b0;
                    mac_valid_q <= 1'b0;
                    state_q <= ST_STREAM;
                end
                ST_STREAM: begin end
                ST_DRAIN: if (!read_pending_q && !mac_valid_q)
                    state_q <= ST_RETIRE;
                ST_RETIRE: if (tile_retire) begin
                    if (!tile_m_q) begin
                        tile_m_q <= 1'b1;
                        state_q <= ST_TILE;
                    end else if (b_panel_q == 3'd5) begin
                        state_q <= ST_DONE;
                    end else begin
                        b_panel_q <= b_panel_q + 1'b1;
                        tile_m_q <= 1'b0;
                        state_q <= ST_LOAD_B;
                    end
                end
                ST_DONE: if (group_ack) begin
                    state_q <= ST_IDLE;
                    if (second_group_q) begin
                        saved_valid_q <= 1'b0;
                    end else begin
                        saved_valid_q <= 1'b1;
                        saved_projection_q <= projection_q;
                        saved_k_q <= k_q;
                        saved_generation_q <= generation_q;
                        saved_za_q <= za_q;
                    end
                end
                default: begin end
            endcase
        end
    end

endmodule

`default_nettype wire
