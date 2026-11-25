`default_nettype none
module work_validator #(
    parameter integer L_VALIDATE = 1
) (
    input wire logic clk_compute, rst_compute,
    input wire logic validate_req, cancel,
    input wire logic [31:0] block_id, shape_id, work_id,
    input wire logic [31:0] expect_in_bytes, expect_out_bytes,
    output logic validate_rsp, validate_ok, pending,
    output logic [31:0] validate_code
);
    import m6_control_params_pkg::*;
    logic valid_q;
    integer remaining_q;
    logic [64:0] row;
    assign row = lookup_work(block_id, shape_id, work_id);
    // A response already due on this edge remains observable for error priority;
    // cancel removes pending work after the edge and prevents a stale response.
    assign validate_rsp = pending && (remaining_q == 1);
    assign validate_ok = valid_q;
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            pending <= 1'b0;
            valid_q <= 1'b0;
            validate_code <= ERR_NONE;
            remaining_q <= 0;
        end else if (cancel) begin
            pending <= 1'b0;
            valid_q <= 1'b0;
            validate_code <= ERR_NONE;
            remaining_q <= 0;
        end else if (validate_req && !pending) begin
            pending <= 1'b1;
            valid_q <= row[64] && (row[63:32] == expect_in_bytes) && (row[31:0] == expect_out_bytes);
            if (!row[64]) validate_code <= ERR_SELECTION;
            else if (row[63:32] != expect_in_bytes) validate_code <= ERR_EXPECT_IN;
            else if (row[31:0] != expect_out_bytes) validate_code <= ERR_EXPECT_OUT;
            else validate_code <= ERR_NONE;
            remaining_q <= L_VALIDATE;
        end else if (pending) begin
            if (remaining_q <= 1) begin
                pending <= 1'b0;
                remaining_q <= 0;
            end else remaining_q <= remaining_q - 1;
        end
    end
endmodule
`default_nettype wire
