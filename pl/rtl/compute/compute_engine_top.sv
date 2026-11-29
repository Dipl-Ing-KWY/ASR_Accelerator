`default_nettype none
// Synthetic profile only: integer centered MAC, scalar zero points, no bias.
module compute_engine_top #(
    parameter integer M_ROWS=4, N_COLS=4, MAX_SLICE_K=64,
    parameter integer MAX_TOTAL_K=4096, ACC_WIDTH=32,
    parameter DSP_MAPPING="no",
    parameter integer DSP_ROWS=-1,
    parameter bit MAC_PIPELINE=1'b0,
    parameter bit BROADCAST_OPERANDS=1'b0,
    parameter integer WEIGHT_MODE=0,
    parameter bit W4_EXTRA_PIPELINE=1'b0,
    parameter bit W4_TILE_PIPELINE=1'b0,
    parameter integer W4_CTRL_BANK_ROWS=4,
    parameter integer W4_CTRL_BANK_COLS=8
) (
    input wire logic clk_compute, rst_compute, cancel,
    input wire logic tile_req_valid, output logic tile_req_ready,
    input wire logic [31:0] tile_req_tag,
    input wire logic [15:0] tile_req_slice_id,
    input wire logic tile_req_first_k, tile_req_last_k,
    input wire logic [15:0] tile_req_m_valid, tile_req_n_valid, tile_req_k_valid,
    input wire logic [31:0] tile_req_k0, tile_req_batch, tile_req_m0, tile_req_n0, tile_req_arith_cfg,
    input wire logic tile_req_a_signed, tile_req_b_signed,
    input wire logic [7:0] tile_req_za, tile_req_zb,
    input wire logic mac_valid, output logic mac_ready,
    input wire logic [31:0] mac_tag,
    input wire logic [15:0] mac_slice_id, mac_q,
    input wire logic [8*M_ROWS-1:0] mac_a,
    input wire logic [8*N_COLS-1:0] mac_b,
    output logic result_valid, input wire logic result_ready,
    output logic [31:0] result_tag,
    output logic [15:0] result_row, result_col,
    output logic signed [ACC_WIDTH-1:0] result_value,
    output logic result_last,
    output logic slice_rsp_valid, input wire logic slice_rsp_ready,
    output logic [31:0] slice_rsp_tag,
    output logic [15:0] slice_rsp_slice_id,
    output logic slice_rsp_last_k,
    output logic fault, quiescent,
    output logic [15:0] accepted_count, committed_count
);
    localparam bit PIPE_MAC = MAC_PIPELINE || WEIGHT_MODE != 0;
    localparam integer ARRAY_DELAY = (BROADCAST_OPERANDS || WEIGHT_MODE != 0) ? 0 : M_ROWS + N_COLS - 2;
    localparam bit PIPE_W4_RESULT = (WEIGHT_MODE != 0) && W4_EXTRA_PIPELINE;
    localparam integer D = ARRAY_DELAY + (PIPE_MAC ? 2 : 0) + (PIPE_W4_RESULT ? 1 : 0);
    localparam integer PIPE_WIDTH = (D > 0) ? D : 1;
    localparam integer K_COUNT_W = $clog2(64'(MAX_TOTAL_K)+1);
    localparam integer SLICE_COUNT_W = (MAX_SLICE_K >= 65535) ? 16 : $clog2(MAX_SLICE_K+1);
    localparam integer ROW_W = (M_ROWS > 1) ? $clog2(M_ROWS) : 1;
    localparam integer COL_W = (N_COLS > 1) ? $clog2(N_COLS) : 1;
    typedef enum logic [2:0] {IDLE, ACCEPT, DRAIN, OUTPUT, RESP, BETWEEN} state_t;
    state_t state;
    logic [31:0] tag_q, batch_q, m0_q, n0_q, total_k_q;
    logic [15:0] slice_q, next_slice_q, mv_q, nv_q;
    logic [SLICE_COUNT_W-1:0] last_mac_index_q, accepted_q, committed_q, accepted_next, committed_next;
    logic [ROW_W-1:0] row_q, last_row_q;
    logic [COL_W-1:0] col_q, last_col_q;
    logic last_q, as_q, bs_q;
    logic [7:0] za_q, zb_q;
    logic [PIPE_WIDTH-1:0] commit_pipe;
    logic [M_ROWS*9-1:0] a_center;
    logic [N_COLS*9-1:0] b_center;
    logic [M_ROWS*9-1:0] array_a;
    logic [N_COLS*9-1:0] array_b;
    logic array_valid;
    logic [M_ROWS-1:0] row_mask;
    logic [N_COLS-1:0] col_mask;
    logic [M_ROWS*N_COLS*ACC_WIDTH-1:0] acc_values;
    logic tile_fire, mac_fire, bad_tile, bad_mac, wave_in, commit_event, flush_array, end_of_row;
    logic flush_mac, fault_event, legal_tile_fire;
    logic [K_COUNT_W:0] requested_end_k, validated_end_k;
    logic tile_slot, tile_prepared;
    logic [3:0] tile_errors;
    logic bad_weight_lane, bad_mac_index;
    integer i;
    function automatic signed [8:0] decode8(input logic [7:0] x, input logic is_signed);
        decode8 = $signed({(is_signed && x[7]), x});
    endfunction
    always @* begin
        for (integer j=0; j<M_ROWS; j=j+1)
            a_center[j*9 +: 9] = decode8(mac_a[j*8 +: 8], as_q) - decode8(za_q, as_q);
        for (integer j=0; j<N_COLS; j=j+1)
            b_center[j*9 +: 9] = (WEIGHT_MODE != 0) ? decode8(mac_b[j*8 +: 8], 1'b1) :
                                 decode8(mac_b[j*8 +: 8], bs_q) - decode8(zb_q, bs_q);
    end
    assign tile_slot = !rst_compute && !cancel && !fault && (state == IDLE || state == BETWEEN);
    assign tile_req_ready = tile_slot && tile_prepared;
    // ACCEPT is exited on the last transfer. The counter bound is enforced
    // by that transition and need not be in the ready/flush fan-out cone.
    assign mac_ready = !rst_compute && !cancel && !fault && state == ACCEPT;
    assign tile_fire = tile_req_valid && tile_req_ready;
    assign mac_fire = mac_valid && mac_ready;
    // Reject high bits before using the bounded adder. This keeps the check
    // exact while sizing the carry chain to this profile's maximum K.
    assign requested_end_k = {1'b0,K_COUNT_W'(tile_req_k0)} + {1'b0,K_COUNT_W'(tile_req_k_valid)};
    assign tile_errors[0] = tile_req_m_valid == 0 || tile_req_m_valid > M_ROWS ||
        tile_req_n_valid == 0 || tile_req_n_valid > N_COLS ||
        tile_req_k_valid == 0 || tile_req_k_valid > MAX_SLICE_K;
    assign tile_errors[1] =
        (tile_req_k0 >> K_COUNT_W) != 0 || (tile_req_k_valid >> K_COUNT_W) != 0 ||
        requested_end_k > MAX_TOTAL_K;
    assign tile_errors[2] = tile_req_arith_cfg != 0 ||
        (WEIGHT_MODE != 0 && (!tile_req_b_signed || tile_req_zb != 0));
    assign tile_errors[3] =
        ((state == IDLE) ? (!tile_req_first_k || tile_req_slice_id != 0 || tile_req_k0 != 0) :
          (tile_req_first_k || slice_q == 16'hffff || tile_req_slice_id != next_slice_q ||
           tile_req_k0 != total_k_q || tile_req_tag != tag_q || tile_req_m_valid != mv_q ||
           tile_req_n_valid != nv_q || tile_req_batch != batch_q || tile_req_m0 != m0_q ||
           tile_req_n0 != n0_q || tile_req_a_signed != as_q ||
           tile_req_b_signed != bs_q || tile_req_za != za_q || tile_req_zb != zb_q));
    if (WEIGHT_MODE != 0 && W4_TILE_PIPELINE) begin : prepare_descriptor
        logic [3:0] errors_q;
        logic [K_COUNT_W:0] end_k_q;
        always_ff @(posedge clk_compute) begin
            if (!tile_slot || tile_fire || !tile_req_valid) tile_prepared <= 1'b0;
            else if (!tile_prepared) begin
                // The source holds the offered request stable until handshake.
                tile_prepared <= 1'b1;
                errors_q <= tile_errors;
                end_k_q <= requested_end_k;
            end
        end
        assign bad_tile = |errors_q;
        assign validated_end_k = end_k_q;
    end else begin : direct_descriptor
        assign tile_prepared = 1'b1;
        assign bad_tile = |tile_errors;
        assign validated_end_k = requested_end_k;
    end
    if (WEIGHT_MODE != 0) begin : check_w4_lanes
        logic [N_COLS-1:0] bad_lane;
        for (genvar n=0; n<N_COLS; n=n+1) begin : cols
            assign bad_lane[n] = col_mask[n] && mac_b[n*8+4 +: 4] != {4{mac_b[n*8+3]}};
        end
        assign bad_weight_lane = |bad_lane;
    end else begin : full_width_weights
        assign bad_weight_lane = 1'b0;
    end
    if (PIPE_W4_RESULT) begin : compare_mac_index
        // Three bit-pairs fit in one LUT6. Keep the groups separate to avoid
        // inferring a carry comparator on the path to the accumulator CE.
        localparam integer GROUP_BITS = 3;
        localparam integer NUM_GROUPS = (16 + GROUP_BITS - 1) / GROUP_BITS;
        localparam integer PADDED_BITS = GROUP_BITS * NUM_GROUPS;
        wire [PADDED_BITS-1:0] expected_index = PADDED_BITS'(accepted_q);
        wire [PADDED_BITS-1:0] incoming_index = PADDED_BITS'(mac_q);
        (* keep = "true" *) wire [NUM_GROUPS-1:0] mismatch;
        for (genvar group=0; group<NUM_GROUPS; group=group+1) begin : groups
            assign mismatch[group] = |(expected_index[group*GROUP_BITS +: GROUP_BITS] ^
                                      incoming_index[group*GROUP_BITS +: GROUP_BITS]);
        end
        assign bad_mac_index = |mismatch;
    end else begin : direct_mac_index
        assign bad_mac_index = mac_q != 16'(accepted_q);
    end
    assign bad_mac = mac_tag != tag_q || mac_slice_id != slice_q || bad_mac_index || bad_weight_lane;
    assign wave_in = mac_fire && !bad_mac;
    assign flush_mac = cancel || (mac_fire && bad_mac);
    assign fault_event = (tile_fire && bad_tile) || (mac_fire && bad_mac);
    assign flush_array = cancel || fault_event;
    assign legal_tile_fire = tile_fire && !bad_tile;
    assign accepted_next = accepted_q + 1'b1;
    assign committed_next = committed_q + 1'b1;
    assign accepted_count = 16'(accepted_q);
    assign committed_count = 16'(committed_q);
    always_ff @(posedge clk_compute) begin
        // A request ends the previous slice's count regardless of legality.
        // Keep descriptor comparisons out of the counter register controls.
        if (rst_compute || flush_mac || tile_fire) begin
            accepted_q <= '0;
            committed_q <= '0;
        end else begin
            if (wave_in) accepted_q <= accepted_next;
            if (commit_event && (state == ACCEPT || state == DRAIN)) committed_q <= committed_next;
        end
    end
    generate if (PIPE_MAC) begin : register_centered
        always_ff @(posedge clk_compute) begin
            if (rst_compute || flush_array) array_valid <= 1'b0;
            else array_valid <= wave_in;
            array_a <= a_center;
            array_b <= b_center;
        end
    end else begin : direct_centered
        assign array_valid = wave_in;
        assign array_a = a_center;
        assign array_b = b_center;
    end endgenerate
    generate if (D == 0) begin : direct_commit
        assign commit_event = wave_in;
    end else begin : delayed_commit
        assign commit_event = commit_pipe[D-1];
    end endgenerate
    if (WEIGHT_MODE != 0) begin : narrow_weights
        logic clear_acc_q;
        // The first MAC is captured while this pulse clears the old sum.
        // Its product reaches the accumulator only on a later edge.
        always_ff @(posedge clk_compute)
            clear_acc_q <= legal_tile_fire && state == IDLE;
        // Only MAC faults and cancellation can overlap an in-flight product.
        // A bad descriptor is accepted from IDLE/BETWEEN after MAC drain.
        m8_w4_broadcast_array #(.M_ROWS(M_ROWS), .N_COLS(N_COLS), .ACC_WIDTH(ACC_WIDTH),
                                .CTRL_BANK_ROWS(W4_CTRL_BANK_ROWS), .CTRL_BANK_COLS(W4_CTRL_BANK_COLS),
                                .DSP_MAPPING(DSP_MAPPING), .DSP_ROWS(DSP_ROWS), .PAIR_DSP(WEIGHT_MODE == 2),
                                .REGISTER_CONTRIBUTION(PIPE_W4_RESULT)) array_inst (
            .clk(clk_compute), .rst_compute(rst_compute),
            .clear_acc(clear_acc_q), .flush(flush_mac),
            .in_valid(array_valid), .in_a(array_a), .in_b(array_b), .raw_b(mac_b),
            .row_mask(row_mask), .col_mask(col_mask),
            .accumulators(acc_values)
        );
    end else begin : standard_weights
        systolic_array #(.M_ROWS(M_ROWS), .N_COLS(N_COLS), .ACC_WIDTH(ACC_WIDTH),
                         .DSP_MAPPING(DSP_MAPPING), .DSP_ROWS(DSP_ROWS), .REGISTER_PRODUCT(PIPE_MAC),
                         .BROADCAST_OPERANDS(BROADCAST_OPERANDS)) array_inst (
            .clk(clk_compute), .rst_compute(rst_compute),
            .clear_acc(legal_tile_fire && state == IDLE), .flush(flush_array),
            .in_valid(array_valid), .in_a(array_a), .in_b(array_b), .row_mask(row_mask), .col_mask(col_mask),
            .accumulators(acc_values)
        );
    end
    assign result_valid = state == OUTPUT && !rst_compute && !cancel && !fault;
    assign result_tag = tag_q;
    assign result_row = 16'(row_q);
    assign result_col = 16'(col_q);
    assign result_value = $signed(acc_values[(row_q*N_COLS+col_q)*ACC_WIDTH +: ACC_WIDTH]);
    assign end_of_row = col_q == last_col_q;
    assign result_last = row_q == last_row_q && end_of_row;
    assign slice_rsp_valid = state == RESP && !rst_compute && !cancel && !fault;
    assign slice_rsp_tag = tag_q;
    assign slice_rsp_slice_id = slice_q;
    assign slice_rsp_last_k = last_q;
    assign quiescent = (state == IDLE || fault) && commit_pipe == '0 && !result_valid && !slice_rsp_valid;
    always_ff @(posedge clk_compute) begin
        if (rst_compute) fault <= 1'b0;
        else if (fault_event) fault <= 1'b1;
        if (rst_compute || flush_array) commit_pipe <= '0;
        else if (D != 0) begin
            commit_pipe[0] <= wave_in;
            for (i=1; i<PIPE_WIDTH; i=i+1) commit_pipe[i] <= commit_pipe[i-1];
        end
    end

    // Sticky fault masks every handshake and invalidates the context. Its
    // checker does not need to drive the state register's same-edge controls.
    always_ff @(posedge clk_compute) begin
        if (rst_compute || cancel) state <= IDLE;
        else begin
            case (state)
                IDLE, BETWEEN: if (tile_fire) state <= ACCEPT;
                ACCEPT: begin
                    if (mac_fire && accepted_q == last_mac_index_q) state <= DRAIN;
                    if (commit_event && committed_q == last_mac_index_q) begin
                        if (last_q) state <= OUTPUT; else state <= RESP;
                    end
                end
                DRAIN: if (commit_event && committed_q == last_mac_index_q) begin
                    if (last_q) state <= OUTPUT; else state <= RESP;
                end
                OUTPUT: if (result_valid && result_ready && result_last) state <= RESP;
                RESP: if (slice_rsp_valid && slice_rsp_ready) begin
                    if (last_q) state <= IDLE; else state <= BETWEEN;
                end
                default: state <= IDLE;
            endcase
        end
    end

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            tag_q <= '0; batch_q <= '0; m0_q <= '0; n0_q <= '0; total_k_q <= '0;
            slice_q <= '0; next_slice_q <= '0; mv_q <= '0; nv_q <= '0; last_mac_index_q <= '0;
            row_q <= '0; col_q <= '0;
            last_row_q <= '0; last_col_q <= '0; row_mask <= '0; col_mask <= '0;
            last_q <= 1'b0; as_q <= 1'b0; bs_q <= 1'b0; za_q <= '0; zb_q <= '0;
        end else if (legal_tile_fire) begin
            tag_q <= tile_req_tag; slice_q <= tile_req_slice_id;
            next_slice_q <= tile_req_slice_id + 16'd1;
            mv_q <= tile_req_m_valid; nv_q <= tile_req_n_valid;
            last_mac_index_q <= SLICE_COUNT_W'(tile_req_k_valid - 16'd1);
            // Decode geometry on request acceptance, before any MAC or result can fire.
            last_row_q <= ROW_W'(tile_req_m_valid - 16'd1);
            last_col_q <= COL_W'(tile_req_n_valid - 16'd1);
            for (integer r=0; r<M_ROWS; r=r+1)
                row_mask[r] <= (r < tile_req_m_valid);
            for (integer c=0; c<N_COLS; c=c+1)
                col_mask[c] <= (c < tile_req_n_valid);
            batch_q <= tile_req_batch; m0_q <= tile_req_m0; n0_q <= tile_req_n0;
            as_q <= tile_req_a_signed; bs_q <= tile_req_b_signed;
            za_q <= tile_req_za; zb_q <= tile_req_zb; last_q <= tile_req_last_k;
            total_k_q <= 32'(validated_end_k);
            row_q <= '0; col_q <= '0;
        end else if (result_valid && result_ready && !result_last) begin
            if (end_of_row) begin col_q <= '0; row_q <= row_q + 1'b1; end
            else col_q <= col_q + 1'b1;
        end
    end
endmodule
`default_nettype wire


