`default_nettype none
module event_irq (
    input wire logic clk_compute, rst_compute,
    input wire logic start,
    input wire logic [2:0] clear_mask,
    input wire logic [2:0] irq_enable,
    input wire logic done_set, error_set, aborted_set,
    input wire logic [31:0] fault_code, fault_tag,
    output logic [2:0] irq_status,
    output logic [31:0] error_code, error_tag,
    output logic irq
);
    logic first_error_valid_q;
    assign irq = |(irq_status & irq_enable);
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            irq_status <= 3'b0;
            error_code <= 32'b0;
            error_tag <= 32'b0;
            first_error_valid_q <= 1'b0;
        end else begin
            irq_status <= (irq_status & ~clear_mask) | {aborted_set, error_set, done_set};
            if (start) begin
                first_error_valid_q <= 1'b0;
                error_code <= 32'b0;
                error_tag <= 32'b0;
            end else if (error_set && !first_error_valid_q) begin
                first_error_valid_q <= 1'b1;
                error_code <= fault_code;
                error_tag <= fault_tag;
            end
        end
    end
endmodule
`default_nettype wire
