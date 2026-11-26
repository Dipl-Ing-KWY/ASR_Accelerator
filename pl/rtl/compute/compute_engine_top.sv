`default_nettype none
// Synthetic profile only: integer centered MAC, scalar zero points, no bias.
module compute_engine_top #(
    parameter integer M_ROWS=4, N_COLS=4, MAX_SLICE_K=64,
    parameter integer MAX_TOTAL_K=4096, ACC_WIDTH=32,
    parameter DSP_MAPPING="no",
    parameter integer DSP_ROWS=-1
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
    localparam integer D = M_ROWS + N_COLS - 2;
    localparam integer PIPE_WIDTH = (D > 0) ? D : 1;
    typedef enum logic [2:0] {IDLE, ACCEPT, DRAIN, OUTPUT, RESP, BETWEEN} state_t;
    state_t state;
    logic [31:0] tag_q, batch_q, m0_q, n0_q, cfg_q, total_k_q;
    logic [15:0] slice_q, mv_q, nv_q, kv_q, row_q, col_q;
    logic last_q, as_q, bs_q;
    logic [7:0] za_q, zb_q;
    logic [PIPE_WIDTH-1:0] commit_pipe;
    logic [M_ROWS*9-1:0] a_center;
    logic [N_COLS*9-1:0] b_center;
    logic [M_ROWS-1:0] row_mask;
    logic [N_COLS-1:0] col_mask;
    logic [M_ROWS*N_COLS*ACC_WIDTH-1:0] acc_values;
    logic tile_fire, mac_fire, bad_tile, bad_mac, wave_in, commit_event, flush_array;
    integer i;
    function automatic signed [8:0] decode8(input logic [7:0] x, input logic is_signed);
        decode8 = $signed({(is_signed && x[7]), x});
    endfunction
    always @* begin
        for (integer j=0; j<M_ROWS; j=j+1) begin
            a_center[j*9 +: 9] = decode8(mac_a[j*8 +: 8], as_q) - decode8(za_q, as_q);
            row_mask[j] = (j < mv_q);
        end
        for (integer j=0; j<N_COLS; j=j+1) begin
            b_center[j*9 +: 9] = decode8(mac_b[j*8 +: 8], bs_q) - decode8(zb_q, bs_q);
            col_mask[j] = (j < nv_q);
        end
    end
    assign tile_req_ready = !rst_compute && !cancel && !fault && (state == IDLE || state == BETWEEN);
    assign mac_ready = !rst_compute && !cancel && !fault && state == ACCEPT && accepted_count < kv_q;
    assign tile_fire = tile_req_valid && tile_req_ready;
    assign mac_fire = mac_valid && mac_ready;
    assign bad_tile = tile_req_m_valid == 0 || tile_req_m_valid > M_ROWS ||
        tile_req_n_valid == 0 || tile_req_n_valid > N_COLS ||
        tile_req_k_valid == 0 || tile_req_k_valid > MAX_SLICE_K ||
        ({1'b0,tile_req_k0} + {17'b0,tile_req_k_valid}) > MAX_TOTAL_K || tile_req_arith_cfg != 0 ||
        ((state == IDLE) ? (!tile_req_first_k || tile_req_slice_id != 0 || tile_req_k0 != 0) :
          (tile_req_first_k || slice_q == 16'hffff || tile_req_slice_id != slice_q + 16'd1 ||
           tile_req_k0 != total_k_q || tile_req_tag != tag_q || tile_req_m_valid != mv_q ||
           tile_req_n_valid != nv_q || tile_req_batch != batch_q || tile_req_m0 != m0_q ||
           tile_req_n0 != n0_q || tile_req_arith_cfg != cfg_q || tile_req_a_signed != as_q ||
           tile_req_b_signed != bs_q || tile_req_za != za_q || tile_req_zb != zb_q));
    assign bad_mac = mac_tag != tag_q || mac_slice_id != slice_q || mac_q != accepted_count;
    assign wave_in = mac_fire && !bad_mac;
    assign flush_array = cancel || (tile_fire && bad_tile) || (mac_fire && bad_mac);
    generate if (D == 0) begin : direct_commit
        assign commit_event = wave_in;
    end else begin : delayed_commit
        assign commit_event = commit_pipe[D-1];
    end endgenerate
    systolic_array #(.M_ROWS(M_ROWS), .N_COLS(N_COLS), .ACC_WIDTH(ACC_WIDTH),
                     .DSP_MAPPING(DSP_MAPPING), .DSP_ROWS(DSP_ROWS)) array_inst (
        .clk(clk_compute), .rst_compute(rst_compute),
        .clear_acc(tile_fire && !bad_tile && state == IDLE), .flush(flush_array),
        .in_valid(wave_in), .in_a(a_center), .in_b(b_center), .row_mask(row_mask), .col_mask(col_mask),
        .accumulators(acc_values)
    );
    assign result_valid = state == OUTPUT && !rst_compute && !cancel && !fault;
    assign result_tag = tag_q;
    assign result_row = row_q;
    assign result_col = col_q;
    assign result_value = $signed(acc_values[(row_q*N_COLS+col_q)*ACC_WIDTH +: ACC_WIDTH]);
    assign result_last = row_q == mv_q-1'b1 && col_q == nv_q-1'b1;
    assign slice_rsp_valid = state == RESP && !rst_compute && !cancel && !fault;
    assign slice_rsp_tag = tag_q;
    assign slice_rsp_slice_id = slice_q;
    assign slice_rsp_last_k = last_q;
    assign quiescent = state == IDLE && commit_pipe == '0 && !result_valid && !slice_rsp_valid;
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state <= IDLE; fault <= 1'b0; commit_pipe <= '0;
            accepted_count <= '0; committed_count <= '0;
            tag_q <= '0; batch_q <= '0; m0_q <= '0; n0_q <= '0; cfg_q <= '0; total_k_q <= '0;
            slice_q <= '0; mv_q <= '0; nv_q <= '0; kv_q <= '0; row_q <= '0; col_q <= '0;
            last_q <= 1'b0; as_q <= 1'b0; bs_q <= 1'b0; za_q <= '0; zb_q <= '0;
        end else if (flush_array) begin
            state <= IDLE; commit_pipe <= '0; accepted_count <= '0; committed_count <= '0;
            if (!cancel) fault <= 1'b1;
        end else begin
            commit_pipe[0] <= wave_in;
            for (i=1; i<PIPE_WIDTH; i=i+1) commit_pipe[i] <= commit_pipe[i-1];
            if (D == 0) commit_pipe <= '0;
            if (commit_event && (state == ACCEPT || state == DRAIN)) committed_count <= committed_count + 1'b1;
            case (state)
                IDLE, BETWEEN: if (tile_fire) begin
                    tag_q <= tile_req_tag; slice_q <= tile_req_slice_id;
                    mv_q <= tile_req_m_valid; nv_q <= tile_req_n_valid; kv_q <= tile_req_k_valid;
                    batch_q <= tile_req_batch; m0_q <= tile_req_m0; n0_q <= tile_req_n0;
                    cfg_q <= tile_req_arith_cfg; as_q <= tile_req_a_signed; bs_q <= tile_req_b_signed;
                    za_q <= tile_req_za; zb_q <= tile_req_zb; last_q <= tile_req_last_k;
                    total_k_q <= tile_req_k0 + tile_req_k_valid;
                    accepted_count <= '0; committed_count <= '0; row_q <= '0; col_q <= '0;
                    state <= ACCEPT;
                end
                ACCEPT: begin
                    if (mac_fire) begin
                        accepted_count <= accepted_count + 1'b1;
                        if (accepted_count + 1'b1 == kv_q) state <= DRAIN;
                    end
                    if (commit_event && committed_count + 1'b1 == kv_q) begin
                        if (last_q) state <= OUTPUT; else state <= RESP;
                    end
                end
                DRAIN: if (commit_event && committed_count + 1'b1 == kv_q) begin
                    if (last_q) state <= OUTPUT; else state <= RESP;
                end
                OUTPUT: if (result_valid && result_ready) begin
                    if (result_last) state <= RESP;
                    else if (col_q + 1'b1 == nv_q) begin col_q <= '0; row_q <= row_q + 1'b1; end
                    else col_q <= col_q + 1'b1;
                end
                RESP: if (slice_rsp_valid && slice_rsp_ready) begin
                    if (last_q) state <= IDLE; else state <= BETWEEN;
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
`default_nettype wire


