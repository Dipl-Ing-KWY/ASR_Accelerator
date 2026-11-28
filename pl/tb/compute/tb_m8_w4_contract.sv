`timescale 1ns/1ps
module tb_m8_w4_contract #(
    parameter integer WEIGHT_MODE = 2
);
    reg clk = 0;
    always #5 clk = ~clk;
    reg rst = 1, req = 0, valid = 0, signed_b = 1;
    reg [7:0] zb = 0;
    reg [15:0] n_valid = 1;
    reg [15:0] weights = 0;
    wire req_ready, mac_ready, fault, quiescent, result_valid, result_last;
    wire [15:0] col;
    wire [31:0] result_value;
    wire response;

    compute_engine_top #(.M_ROWS(1), .N_COLS(2), .DSP_ROWS(1), .WEIGHT_MODE(WEIGHT_MODE)) dut (
        .clk_compute(clk), .rst_compute(rst), .cancel(1'b0),
        .tile_req_valid(req), .tile_req_ready(req_ready), .tile_req_tag(32'd3),
        .tile_req_slice_id(16'd0), .tile_req_first_k(1'b1), .tile_req_last_k(1'b1),
        .tile_req_m_valid(16'd1), .tile_req_n_valid(n_valid), .tile_req_k_valid(16'd1),
        .tile_req_k0(32'd0), .tile_req_batch(32'd0), .tile_req_m0(32'd0),
        .tile_req_n0(32'd0), .tile_req_arith_cfg(32'd0),
        .tile_req_a_signed(1'b0), .tile_req_b_signed(signed_b),
        .tile_req_za(8'd0), .tile_req_zb(zb),
        .mac_valid(valid), .mac_ready(mac_ready), .mac_tag(32'd3),
        .mac_slice_id(16'd0), .mac_q(16'd0), .mac_a(8'd255), .mac_b(weights),
        .result_valid(result_valid), .result_ready(1'b0), .result_tag(), .result_row(),
        .result_col(col), .result_value(result_value), .result_last(result_last),
        .slice_rsp_valid(response), .slice_rsp_ready(1'b0), .slice_rsp_tag(),
        .slice_rsp_slice_id(), .slice_rsp_last_k(),
        .fault(fault), .quiescent(quiescent), .accepted_count(), .committed_count()
    );

    task automatic reset;
        @(negedge clk);
        rst = 1;
        @(negedge clk);
        rst = 0;
    endtask

    task automatic request(input bit b_signed, input [7:0] zero, input [15:0] columns);
        @(negedge clk);
        signed_b = b_signed;
        zb = zero;
        n_valid = columns;
        req = 1;
        @(posedge clk);
        if (!req_ready) $fatal(1, "request not accepted");
        @(negedge clk);
        req = 0;
    endtask

    task automatic vector(input [15:0] b);
        @(negedge clk);
        weights = b;
        valid = 1;
        @(posedge clk);
        if (!mac_ready) $fatal(1, "vector not accepted");
        @(negedge clk);
        valid = 0;
    endtask

    task automatic rejected;
        repeat (4) begin
            @(negedge clk);
            if (!fault || !quiescent || mac_ready || result_valid || response)
                $fatal(1, "illegal W4 input was not discarded");
        end
    endtask

    initial begin
        reset();
        request(0, 0, 1);
        rejected();
        reset();
        request(1, 1, 1);
        rejected();
        reset();
        request(1, 0, 2);
        vector(16'h08f8);
        rejected();
        reset();
        request(1, 0, 1);
        vector(16'h08f8);
        repeat (4) @(negedge clk);
        if (fault || !result_valid || !result_last || col != 0 || $signed(result_value) != -2040)
            $fatal(1, "masked malformed lane affected legal W4 accumulation");
        $display("PASS W4 contract mode=%0d", WEIGHT_MODE);
        $finish;
    end
    initial #3000 $fatal(1, "watchdog");
endmodule
