`default_nettype none
// Board-only self-check for the non-deployable synthetic arithmetic profile.
// start must remain low for at least one clock before each run; done is sticky.
module m8_board_smoke (
    input wire clk,
    input wire start,
    output wire done,
    output wire pass,
    output wire [31:0] signature
);
    localparam [31:0] TAG = 32'h83c15a27;
    localparam [3:0] REQ0=0, VEC0=1, VEC1=2, RSP0=3,
                     REQ1=4, VEC2=5, RESULTS=6, RSP1=7, FINISHED=8;
    reg [3:0] state;
    reg done_q, pass_q;
    reg [31:0] signature_q;
    reg [9:0] timeout_q;
    reg [4:0] result_index;
    wire tile_ready, mac_ready, result_valid, result_last, rsp_valid, rsp_last;
    wire [31:0] result_tag, rsp_tag;
    wire [15:0] result_row, result_col, rsp_slice, accepted_count, committed_count;
    wire signed [31:0] result_value;
    wire fault, quiescent;
    wire second_slice = (state == REQ1 || state == VEC2 || state == RESULTS || state == RSP1);
    wire tile_valid = (state == REQ0 || state == REQ1);
    wire mac_valid = (state == VEC0 || state == VEC1 || state == VEC2);
    // Lowest byte is row/column zero; A is signed and B unsigned.
    wire [31:0] a_vector = (state == VEC0) ? 32'hff0502fd :
                           (state == VEC1) ? 32'h0301fe04 : 32'h02fc03ff;
    wire [31:0] b_vector = (state == VEC0) ? 32'h02090501 :
                           (state == VEC1) ? 32'h06000307 : 32'h01040802;
    wire [15:0] q_value = (state == VEC1) ? 16'd1 : 16'd0;
    assign done = done_q;
    assign pass = pass_q;
    assign signature = signature_q;

    function automatic [31:0] expected(input [3:0] idx);
        begin
            case (idx)
                4'd0: expected=32'd27; 4'd1: expected=-32'sd1;
                4'd2: expected=-32'sd24; 4'd3: expected=32'd20;
                4'd4: expected=-32'sd8; 4'd5: expected=32'd32;
                4'd6: expected=32'd31; 4'd7: expected=-32'sd8;
                4'd8: expected=32'd4; 4'd9: expected=32'd2;
                4'd10: expected=32'd32; 4'd11: expected=32'd11;
                4'd12: expected=32'd20; 4'd13: expected=32'd22;
                4'd14: expected=-32'sd2; 4'd15: expected=32'd13;
                default: expected=32'd0;
            endcase
        end
    endfunction

    compute_engine_top #(.M_ROWS(4), .N_COLS(4), .MAX_SLICE_K(64),
                         .MAX_TOTAL_K(4096), .ACC_WIDTH(32)) dut (
        .clk_compute(clk), .rst_compute(!start), .cancel(1'b0),
        .tile_req_valid(tile_valid), .tile_req_ready(tile_ready), .tile_req_tag(TAG),
        .tile_req_slice_id(second_slice ? 16'd1 : 16'd0),
        .tile_req_first_k(!second_slice), .tile_req_last_k(second_slice),
        .tile_req_m_valid(16'd4), .tile_req_n_valid(16'd4),
        .tile_req_k_valid(second_slice ? 16'd1 : 16'd2),
        .tile_req_k0(second_slice ? 32'd2 : 32'd0),
        .tile_req_batch(32'd3), .tile_req_m0(32'd8), .tile_req_n0(32'd12),
        .tile_req_arith_cfg(32'd0), .tile_req_a_signed(1'b1), .tile_req_b_signed(1'b0),
        .tile_req_za(8'hff), .tile_req_zb(8'd2),
        .mac_valid(mac_valid), .mac_ready(mac_ready), .mac_tag(TAG),
        .mac_slice_id(second_slice ? 16'd1 : 16'd0), .mac_q(q_value),
        .mac_a(a_vector), .mac_b(b_vector),
        .result_valid(result_valid), .result_ready(state == RESULTS),
        .result_tag(result_tag), .result_row(result_row), .result_col(result_col),
        .result_value(result_value), .result_last(result_last),
        .slice_rsp_valid(rsp_valid), .slice_rsp_ready(state == RSP0 || state == RSP1),
        .slice_rsp_tag(rsp_tag), .slice_rsp_slice_id(rsp_slice), .slice_rsp_last_k(rsp_last),
        .fault(fault), .quiescent(quiescent),
        .accepted_count(accepted_count), .committed_count(committed_count)
    );
    always @(posedge clk) begin
        if (!start) begin
            state <= REQ0; done_q <= 1'b0; pass_q <= 1'b0;
            signature_q <= 32'd0; timeout_q <= 10'd0; result_index <= 5'd0;
        end else if (!done_q) begin
            timeout_q <= timeout_q + 10'd1;
            if (fault || timeout_q == 10'd1023 ||
                (result_valid && state != RESULTS) ||
                (rsp_valid && state != RSP0 && state != RSP1) ||
                committed_count > accepted_count) begin
                done_q <= 1'b1; pass_q <= 1'b0; signature_q <= 32'h4d384552; state <= FINISHED;
            end else begin
                case (state)
                    REQ0: if (tile_ready) state <= VEC0;
                    VEC0: if (mac_ready) state <= VEC1;
                    VEC1: if (mac_ready) state <= RSP0;
                    RSP0: if (rsp_valid) begin
                        if (rsp_tag != TAG || rsp_slice != 16'd0 || rsp_last ||
                            accepted_count != 16'd2 || committed_count != 16'd2) begin
                            done_q <= 1'b1; pass_q <= 1'b0; signature_q <= 32'h4d384552; state <= FINISHED;
                        end else state <= REQ1;
                    end
                    REQ1: if (tile_ready) state <= VEC2;
                    VEC2: if (mac_ready) state <= RESULTS;
                    RESULTS: if (result_valid) begin
                        if (result_tag != TAG || result_row != {14'd0,result_index[3:2]} ||
                            result_col != {14'd0,result_index[1:0]} ||
                            result_last != (result_index == 5'd15) ||
                            result_value != expected(result_index[3:0]) ||
                            accepted_count != 16'd1 || committed_count != 16'd1) begin
                            done_q <= 1'b1; pass_q <= 1'b0; signature_q <= 32'h4d384552; state <= FINISHED;
                        end else if (result_index == 5'd15) state <= RSP1;
                        else result_index <= result_index + 5'd1;
                    end
                    RSP1: if (rsp_valid) begin
                        done_q <= 1'b1; state <= FINISHED;
                        if (rsp_tag == TAG && rsp_slice == 16'd1 && rsp_last &&
                            accepted_count == 16'd1 && committed_count == 16'd1) begin
                            pass_q <= 1'b1; signature_q <= 32'h4d385041;
                        end else begin
                            pass_q <= 1'b0; signature_q <= 32'h4d384552;
                        end
                    end
                    default: begin done_q <= 1'b1; pass_q <= 1'b0; signature_q <= 32'h4d384552; end
                endcase
            end
        end
    end
endmodule
`default_nettype wire
