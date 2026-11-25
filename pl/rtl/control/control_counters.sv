`default_nettype none
// The byte monitors count every accepted byte, including faulting beats.
module control_counters #(
    parameter integer KEEP_WIDTH = 8
) (
    input wire logic clk_compute, rst_compute,
    input wire logic start, busy, count_enable,
    input wire logic in_fire, out_fire,
    input wire logic [KEEP_WIDTH-1:0] in_keep, out_keep,
    input wire logic read_cycles_lo,
    output logic [31:0] in_bytes, out_bytes,
    output logic [31:0] in_bytes_next, out_bytes_next,
    output logic [31:0] cycles_lo, cycles_hi_snapshot,
    output logic in_overflow, out_overflow, cycle_overflow
);
    import m6_control_params_pkg::COUNT_MAX;
    localparam integer BEAT_COUNT_WIDTH = $clog2(KEEP_WIDTH + 1);
    logic [63:0] cycles_q, cycles_snapshot_q;
    logic [32:0] in_sum, out_sum;

    function automatic logic [BEAT_COUNT_WIDTH-1:0] beat_bytes(input logic [KEEP_WIDTH-1:0] keep);
        logic [BEAT_COUNT_WIDTH-1:0] bytes;
        bytes = '0;
        for (integer n = 0; n < KEEP_WIDTH; n = n + 1)
            if (keep[n]) bytes = bytes + 1'b1;
        return bytes;
    endfunction

    // Count TKEEP before adding to the wide counters. Late fire selects the result.
    assign in_sum = (count_enable && in_fire) ? {1'b0, in_bytes} + 33'(beat_bytes(in_keep)) : {1'b0, in_bytes};
    assign out_sum = (count_enable && out_fire) ? {1'b0, out_bytes} + 33'(beat_bytes(out_keep)) : {1'b0, out_bytes};
    assign in_overflow = !start && (in_sum > {1'b0, COUNT_MAX});
    assign out_overflow = !start && (out_sum > {1'b0, COUNT_MAX});
    assign cycle_overflow = !start && busy && (&cycles_q);
    assign in_bytes_next = (in_sum > {1'b0, COUNT_MAX}) ? COUNT_MAX : in_sum[31:0];
    assign out_bytes_next = (out_sum > {1'b0, COUNT_MAX}) ? COUNT_MAX : out_sum[31:0];
    assign cycles_lo = cycles_q[31:0];
    assign cycles_hi_snapshot = cycles_snapshot_q[63:32];
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            in_bytes <= 0;
            out_bytes <= 0;
            cycles_q <= 0;
            cycles_snapshot_q <= 0;
        end else begin
            if (read_cycles_lo) cycles_snapshot_q <= cycles_q;
            if (start) begin
                in_bytes <= 0;
                out_bytes <= 0;
                cycles_q <= 0;
            end else begin
                if (count_enable && in_fire) in_bytes <= in_bytes_next;
                if (count_enable && out_fire) out_bytes <= out_bytes_next;
                if (busy && cycles_q != 64'hffffffffffffffff) cycles_q <= cycles_q + 64'd1;
            end
        end
    end
endmodule
`default_nettype wire
