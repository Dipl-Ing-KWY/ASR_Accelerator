`default_nettype none

module m8_w4_pack_pair (
    input wire logic signed [3:0] w0, w1,
    output logic signed [17:0] packed_weights
);
    logic signed [4:0] packed_high;
    // Sign-extension of the low lane borrows one from the high lane.
    assign packed_high = 5'(w1) - $signed({4'b0, w0[3]});
    assign packed_weights = {packed_high, {9{w0[3]}}, w0};
endmodule

// S=13 reserves a full signed 9x4 product per lane. A negative low
// product borrows one from the arithmetic high lane.
module m8_w4_packed_product #(
    parameter bit REGISTER_PRODUCT = 1'b0
) (
    input wire logic clk,
    input wire logic signed [8:0] a,
    input wire logic signed [17:0] packed_weights,
    output logic signed [12:0] p0, p1
);
    (* use_dsp = "yes" *) logic signed [30:0] product;
    logic signed [30:0] lane_source;
    assign product = a * packed_weights;
    if (REGISTER_PRODUCT) begin : product_stage
        always_ff @(posedge clk) lane_source <= product;
    end else begin : product_bypass
        assign lane_source = product;
    end
    assign p0 = $signed(lane_source[12:0]);
    assign p1 = $signed(lane_source[25:13]) + $signed({12'b0, lane_source[12]});
endmodule

module m8_w4_pair_product #(
    parameter bit REGISTER_PRODUCT = 1'b0
) (
    input wire logic clk,
    input wire logic signed [8:0] a,
    input wire logic signed [3:0] w0, w1,
    output logic signed [12:0] p0, p1
);
    wire signed [17:0] packed_weights;
    m8_w4_pack_pair pack_weights (.w0(w0), .w1(w1), .packed_weights(packed_weights));
    m8_w4_packed_product #(.REGISTER_PRODUCT(REGISTER_PRODUCT)) multiply (
        .clk(clk), .a(a), .packed_weights(packed_weights), .p0(p0), .p1(p1)
    );
endmodule

module m8_w4_broadcast_array #(
    parameter integer M_ROWS = 16,
    parameter integer N_COLS = 16,
    parameter integer ACC_WIDTH = 32,
    parameter bit NARROW_ACC = 1'b0,
    parameter integer MAX_TOTAL_K = 4096,
    parameter DSP_MAPPING = "no",
    parameter integer DSP_ROWS = -1,
    parameter bit PAIR_DSP = 1'b0,
    parameter bit REGISTER_CONTRIBUTION = 1'b0
) (
    input wire logic clk, rst_compute, clear_acc, flush, in_valid,
    input wire logic [M_ROWS*9-1:0] in_a,
    input wire logic [N_COLS*9-1:0] in_b,
    input wire logic [N_COLS*8-1:0] raw_b,
    input wire logic [M_ROWS-1:0] row_mask,
    input wire logic [N_COLS-1:0] col_mask,
    output logic [M_ROWS*N_COLS*ACC_WIDTH-1:0] accumulators
);
    // The W4 centered-A / S4 range is bounded by 255*8 per K step.
    // Only use the 24-bit accumulator when the caller opts in and its
    // configured full-work K bound is within the proven 4096 limit.
    localparam bit USE_NARROW_ACC = NARROW_ACC && (MAX_TOTAL_K > 0) &&
        (MAX_TOTAL_K <= 4096) && (ACC_WIDTH == 32);
    localparam integer INTERNAL_ACC_WIDTH = USE_NARROW_ACC ? 24 : ACC_WIDTH;

    logic product_valid, accum_valid;
    localparam bit PREPACK_WEIGHTS = PAIR_DSP && REGISTER_CONTRIBUTION;
    wire signed [17:0] pair_weights [0:((N_COLS+1)/2)-1];
    if (PREPACK_WEIGHTS) begin : register_pairs
        for (genvar p = 0; p < N_COLS/2; ++p) begin : pairs
            wire signed [17:0] packed_weights;
            logic signed [17:0] weights_q;
            m8_w4_pack_pair pack_weights (
                .w0($signed(raw_b[(2*p)*8 +: 4])), .w1($signed(raw_b[(2*p+1)*8 +: 4])),
                .packed_weights(packed_weights)
            );
            // This edge also captures the centered A and scalar B lanes.
            always_ff @(posedge clk) weights_q <= packed_weights;
            assign pair_weights[p] = weights_q;
        end
    end
    always_ff @(posedge clk)
        product_valid <= in_valid && !rst_compute && !clear_acc && !flush;
    if (REGISTER_CONTRIBUTION) begin : contribution_valid_stage
        always_ff @(posedge clk)
            accum_valid <= product_valid && !rst_compute && !clear_acc && !flush;
    end else begin : direct_contribution_valid
        assign accum_valid = product_valid;
    end

    for (genvar m = 0; m < M_ROWS; ++m) begin : rows
        localparam bit MAP_ROW_TO_DSP = (DSP_ROWS < 0) ? (DSP_MAPPING == "yes") : (m < DSP_ROWS);
        localparam PE_USE_DSP = MAP_ROW_TO_DSP ? "yes" : "no";
        localparam bit PAIR_ROW = PAIR_DSP && MAP_ROW_TO_DSP;
        wire signed [8:0] a = $signed(in_a[m*9 +: 9]);
        wire signed [12:0] contributions [N_COLS-1:0];
        for (genvar n = 0; n < N_COLS; ++n) begin : cols
            wire signed [3:0] b = $signed(in_b[n*9 +: 4]);
            if (PAIR_ROW && (n % 2 == 0) && n+1 < N_COLS) begin : pair_multiply
                if (PREPACK_WEIGHTS) begin : prepacked
                    m8_w4_packed_product #(.REGISTER_PRODUCT(1'b1)) mul (
                        .clk(clk), .a(a), .packed_weights(pair_weights[n/2]),
                        .p0(contributions[n]), .p1(contributions[n+1])
                    );
                end else begin : packed_locally
                    m8_w4_pair_product #(.REGISTER_PRODUCT(1'b1)) mul (
                        .clk(clk), .a(a), .w0(b), .w1($signed(in_b[(n+1)*9 +: 4])),
                        .p0(contributions[n]), .p1(contributions[n+1])
                    );
                end
            end else if (!PAIR_ROW || n % 2 == 0) begin : scalar_multiply
                (* use_dsp = PE_USE_DSP *) logic signed [12:0] product;
                always_ff @(posedge clk) product <= a * b;
                assign contributions[n] = product;
            end
            localparam ACC_USE_DSP = PAIR_ROW && (n % 2 != 0 || n+1 < N_COLS) ? "no" : PE_USE_DSP;
            logic signed [12:0] contribution;
            if (REGISTER_CONTRIBUTION) begin : contribution_stage
                always_ff @(posedge clk) contribution <= contributions[n];
            end else begin : direct_contribution
                assign contribution = contributions[n];
            end
            (* use_dsp = ACC_USE_DSP *) logic signed [INTERNAL_ACC_WIDTH-1:0] acc;
            always_ff @(posedge clk) begin
                if (rst_compute || clear_acc) acc <= '0;
                else if (!flush && accum_valid && row_mask[m] && col_mask[n])
                    acc <= acc + contribution;
            end
            assign accumulators[(m*N_COLS+n)*ACC_WIDTH +: ACC_WIDTH] = $signed(acc);
        end
    end
endmodule
`default_nettype wire
