`default_nettype none
// Synthetic output-stationary array. A vector advances right, B advances down.
// Input lanes are already centered signed nine-bit values. Each wave advances
// on every clock, including bubbles; accumulator arithmetic wraps modulo 2^ACC_WIDTH.
module systolic_array #(
    parameter integer M_ROWS = 4,
    parameter integer N_COLS = 4,
    parameter integer ACC_WIDTH = 32,
    parameter DSP_MAPPING = "no",
    // -1 preserves the legacy all-PE DSP_MAPPING behavior. Otherwise the
    // first DSP_ROWS physical rows use DSPs and remaining rows use LUT logic.
    parameter integer DSP_ROWS = -1,
    parameter bit REGISTER_PRODUCT = 1'b0,
    parameter bit BROADCAST_OPERANDS = 1'b0
) (
    input wire logic clk,
    input wire logic rst_compute,
    input wire logic clear_acc,
    input wire logic flush,
    input wire logic in_valid,
    input wire logic [M_ROWS*9-1:0] in_a,
    input wire logic [N_COLS*9-1:0] in_b,
    input wire logic [M_ROWS-1:0] row_mask,
    input wire logic [N_COLS-1:0] col_mask,
    output logic [M_ROWS*N_COLS*ACC_WIDTH-1:0] accumulators
);
    generate if (M_ROWS == 1 && N_COLS == 1) begin : scalar_array
        logic signed [ACC_WIDTH-1:0] acc_q;
        localparam PE_USE_DSP = (DSP_ROWS < 0) ? DSP_MAPPING :
                                ((DSP_ROWS > 0) ? "yes" : "no");
        (* use_dsp = PE_USE_DSP *) logic signed [17:0] product;
        logic signed [17:0] contribution;
        logic contribution_valid;
        wire operand_valid = in_valid && row_mask[0] && col_mask[0];
        assign product = $signed(in_a[8:0]) * $signed(in_b[8:0]);
        if (REGISTER_PRODUCT) begin : product_stage
            always_ff @(posedge clk) begin
                contribution <= product;
                contribution_valid <= !rst_compute && !flush && !clear_acc && operand_valid;
            end
        end else begin : product_bypass
            assign contribution = product;
            assign contribution_valid = operand_valid;
        end
        assign accumulators = acc_q;
        always_ff @(posedge clk) begin
            if (rst_compute || clear_acc) acc_q <= '0;
            else if (!flush && contribution_valid)
                acc_q <= acc_q + $signed(contribution);
        end
    end else begin : matrix_array
    logic signed [8:0] a_link [0:M_ROWS-1][0:N_COLS-1];
    logic signed [8:0] b_link [0:M_ROWS-1][0:N_COLS-1];
    logic av_link [0:M_ROWS-1][0:N_COLS-1];
    logic bv_link [0:M_ROWS-1][0:N_COLS-1];
    logic signed [ACC_WIDTH-1:0] acc [0:M_ROWS-1][0:N_COLS-1];

    wire [N_COLS-1:0][8:0] b_edge;
    wire [N_COLS-1:0] bv_edge;
    genvar m, n, d;
        for (m = 0; m < M_ROWS; m = m + 1) begin : rows
            wire [m:0][8:0] skew_a;
            wire [m:0] skew_av;
            assign skew_a[0] = $signed(in_a[m*9 +: 9]);
            assign skew_av[0] = in_valid && row_mask[m];
            for (d = 1; !BROADCAST_OPERANDS && d <= m; d = d + 1) begin : delay_a
                logic signed [8:0] a_q;
                logic av_q;
                assign skew_a[d] = a_q;
                assign skew_av[d] = av_q;
                always_ff @(posedge clk) begin
                    if (rst_compute) begin
                        a_q <= '0;
                        av_q <= 1'b0;
                    end else if (flush) begin
                        av_q <= 1'b0;
                    end else begin
                        a_q <= skew_a[d-1];
                        av_q <= skew_av[d-1];
                    end
                end
            end
            for (n = 0; n < N_COLS; n = n + 1) begin : cols
                logic signed [8:0] a_in, b_in;
                logic av_in, bv_in;
                localparam PE_USE_DSP = (DSP_ROWS < 0) ? DSP_MAPPING :
                                        ((m < DSP_ROWS) ? "yes" : "no");
                (* use_dsp = PE_USE_DSP *) logic signed [17:0] product;
                logic signed [17:0] contribution;
                logic contribution_valid;
                if (BROADCAST_OPERANDS) begin : outer_product
                    assign a_in = $signed(in_a[m*9 +: 9]);
                    assign b_in = $signed(in_b[n*9 +: 9]);
                    assign av_in = in_valid && row_mask[m];
                    assign bv_in = col_mask[n];
                end else begin : systolic_links
                    if (n == 0) begin : first_col
                        assign a_in = skew_a[m];
                        assign av_in = skew_av[m];
                    end else begin : other_col
                        assign a_in = a_link[m][n-1];
                        assign av_in = av_link[m][n-1];
                    end
                    if (m == 0) begin : first_row
                        assign b_in = b_edge[n];
                        assign bv_in = bv_edge[n];
                    end else begin : other_row
                        assign b_in = b_link[m-1][n];
                        assign bv_in = bv_link[m-1][n];
                    end
                    always_ff @(posedge clk) begin
                        if (rst_compute) begin
                            a_link[m][n] <= '0;
                            b_link[m][n] <= '0;
                            av_link[m][n] <= 1'b0;
                            bv_link[m][n] <= 1'b0;
                        end else if (flush) begin
                            av_link[m][n] <= 1'b0;
                            bv_link[m][n] <= 1'b0;
                        end else begin
                            a_link[m][n] <= a_in;
                            b_link[m][n] <= b_in;
                            av_link[m][n] <= av_in;
                            bv_link[m][n] <= bv_in;
                        end
                    end
                end
                assign product = a_in * b_in;
                if (REGISTER_PRODUCT) begin : product_stage
                    always_ff @(posedge clk) begin
                        contribution <= product;
                        contribution_valid <= !rst_compute && !flush && !clear_acc && av_in && bv_in;
                    end
                end else begin : product_bypass
                    assign contribution = product;
                    assign contribution_valid = av_in && bv_in;
                end
                assign accumulators[(m*N_COLS+n)*ACC_WIDTH +: ACC_WIDTH] = acc[m][n];
                always_ff @(posedge clk) begin
                    if (rst_compute || clear_acc) acc[m][n] <= '0;
                    else if (!flush && contribution_valid)
                        acc[m][n] <= acc[m][n] + $signed(contribution);
                end
            end
        end
        for (n = 0; !BROADCAST_OPERANDS && n < N_COLS; n = n + 1) begin : col_skew
            wire [n:0][8:0] skew_b;
            wire [n:0] skew_bv;
            assign b_edge[n] = skew_b[n];
            assign bv_edge[n] = skew_bv[n];
            assign skew_b[0] = $signed(in_b[n*9 +: 9]);
            assign skew_bv[0] = in_valid && col_mask[n];
            for (d = 1; d <= n; d = d + 1) begin : delay_b
                logic signed [8:0] b_q;
                logic bv_q;
                assign skew_b[d] = b_q;
                assign skew_bv[d] = bv_q;
                always_ff @(posedge clk) begin
                    if (rst_compute) begin
                        b_q <= '0;
                        bv_q <= 1'b0;
                    end else if (flush) begin
                        bv_q <= 1'b0;
                    end else begin
                        b_q <= skew_b[d-1];
                        bv_q <= skew_bv[d-1];
                    end
                end
            end
        end
    end
    endgenerate
endmodule
`default_nettype wire
