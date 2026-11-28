`timescale 1ns/1ps
module tb_m8_w4_clock_pipeline #(
    parameter integer WEIGHT_MODE = 2,
    parameter bit EXTRA = 1'b1
);
    localparam integer D = 2 + EXTRA;
    localparam integer ROWS = 3, COLS = 3;
    reg clk = 0;
    always #5 clk = ~clk;
    integer cycle = 0;
    always @(posedge clk) cycle <= cycle + 1;

    reg rst=1, cancel=0, req=0, req_last=1;
    reg [15:0] req_slice=0, req_kv=1;
    reg [31:0] req_k0=0;
    reg [31:0] req_tag=32'h51a7;
    wire req_ready;
    reg mac_valid=0;
    reg [15:0] mac_slice=0, mac_q=0;
    reg [31:0] mac_tag=32'h51a7;
    reg [23:0] mac_a=0, mac_b=0;
    wire mac_ready;
    wire result_valid;
    reg result_ready=0;
    wire [31:0] result_tag;
    wire [15:0] result_row, result_col;
    wire signed [31:0] result_value;
    wire result_last;
    wire rsp_valid;
    reg rsp_ready=0;
    wire [31:0] rsp_tag;
    wire [15:0] rsp_slice;
    wire rsp_last;
    wire fault, quiescent;
    wire [15:0] accepted_count, committed_count;

    compute_engine_top #(
        .M_ROWS(ROWS), .N_COLS(COLS), .MAX_SLICE_K(8), .MAX_TOTAL_K(32),
        .ACC_WIDTH(32), .DSP_ROWS(1), .WEIGHT_MODE(WEIGHT_MODE),
        .W4_EXTRA_PIPELINE(EXTRA)
    ) dut (
        .clk_compute(clk), .rst_compute(rst), .cancel(cancel),
        .tile_req_valid(req), .tile_req_ready(req_ready), .tile_req_tag(req_tag),
        .tile_req_slice_id(req_slice), .tile_req_first_k(req_slice==0), .tile_req_last_k(req_last),
        .tile_req_m_valid(16'd3), .tile_req_n_valid(16'd3), .tile_req_k_valid(req_kv),
        .tile_req_k0(req_k0), .tile_req_batch(32'd0), .tile_req_m0(32'd0), .tile_req_n0(32'd0),
        .tile_req_arith_cfg(32'd0), .tile_req_a_signed(1'b0), .tile_req_b_signed(1'b1),
        .tile_req_za(8'd1), .tile_req_zb(8'd0),
        .mac_valid(mac_valid), .mac_ready(mac_ready), .mac_tag(mac_tag),
        .mac_slice_id(mac_slice), .mac_q(mac_q), .mac_a(mac_a), .mac_b(mac_b),
        .result_valid(result_valid), .result_ready(result_ready), .result_tag(result_tag),
        .result_row(result_row), .result_col(result_col), .result_value(result_value), .result_last(result_last),
        .slice_rsp_valid(rsp_valid), .slice_rsp_ready(rsp_ready), .slice_rsp_tag(rsp_tag),
        .slice_rsp_slice_id(rsp_slice), .slice_rsp_last_k(rsp_last),
        .fault(fault), .quiescent(quiescent), .accepted_count(accepted_count), .committed_count(committed_count)
    );

    task automatic tick;
        begin @(posedge clk); #1; end
    endtask

    task automatic reset_dut;
        begin
            @(negedge clk); rst=1; cancel=0; req=0; mac_valid=0; result_ready=0; rsp_ready=0;
            repeat (2) tick();
            @(negedge clk); rst=0;
            tick();
            if (!quiescent || fault) $fatal(1,"reset/quiescent failed");
        end
    endtask

    task automatic request(input integer sl, input integer k0, input integer kv, input bit last);
        begin
            @(negedge clk); req_slice=sl; req_k0=k0; req_kv=kv; req_last=last; req=1;
            @(posedge clk);
            if (!req_ready) $fatal(1,"tile request rejected slice=%0d",sl);
            #1; @(negedge clk); req=0;
            if (!mac_ready) $fatal(1,"first MAC was not ready at E+1 after request");
        end
    endtask

    task automatic send_mac(input integer sl, input integer q, input [23:0] aa, input [23:0] bb, output integer accepted_at);
        begin
            mac_slice=sl; mac_q=q; mac_a=aa; mac_b=bb; mac_valid=1;
            @(posedge clk);
            if (!mac_ready) $fatal(1,"MAC not accepted slice=%0d q=%0d cycle=%0d",sl,q,cycle);
            #1; accepted_at=cycle;
        end
    endtask

    task automatic await_commit(input integer due_cycle, input integer count);
        begin
            while (cycle < due_cycle) tick();
            if (cycle != due_cycle || committed_count != count)
                $fatal(1,"commit timing mismatch expected_cycle=%0d actual_cycle=%0d count=%0d expected_count=%0d",due_cycle,cycle,committed_count,count);
        end
    endtask

    task automatic consume_results;
        integer idx, timeout;
        begin
            result_ready=1; idx=0; timeout=0;
            while (idx<9 && timeout<80) begin
                timeout=timeout+1;
                if (result_valid) begin
                    if (result_tag != 32'h51a7 || result_row != idx/COLS || result_col != idx%COLS ||
                        $signed(result_value) != expected[idx] || result_last != (idx==8))
                        $fatal(1,"result mismatch idx=%0d row=%0d col=%0d got=%0d expected=%0d",idx,result_row,result_col,$signed(result_value),expected[idx]);
                    @(posedge clk); #1;
                    idx=idx+1;
                end else tick();
            end
            result_ready=0;
            if (idx!=9) $fatal(1,"result timeout idx=%0d",idx);
        end
    endtask

    task automatic consume_response(input integer sl, input bit last);
        integer timeout;
        begin
            rsp_ready=1; timeout=0;
            while (!rsp_valid && timeout<20) begin tick(); timeout=timeout+1; end
            if (!rsp_valid || rsp_tag!=32'h51a7 || rsp_slice!=sl || rsp_last!=last)
                $fatal(1,"slice response mismatch slice=%0d",sl);
            tick(); rsp_ready=0;
        end
    endtask

    integer e0,e1,e2;
    integer expected[0:8];
    initial begin
        reset_dut();
        // Independent signed integer oracle: centered A=(255,128,3)-1;
        // W vectors (-8,7,-1), (1,-2,3), (-3,4,2).
        request(0,0,1,0);
        send_mac(0,0,{8'd3,8'd128,8'd255},{8'hff,8'h07,8'hf8},e0);
        @(negedge clk); mac_valid=0;
        await_commit(e0+D,1);
        consume_response(0,0);

        request(1,1,2,1);
        send_mac(1,0,{8'd6,8'd5,8'd4},{8'd3,8'hfe,8'd1},e1);
        send_mac(1,1,{8'd9,8'd8,8'd7},{8'd2,8'd4,8'hfd},e2);
        if (e2 != e1+1) $fatal(1,"accepted MAC throughput was not one/cycle e1=%0d e2=%0d",e1,e2);
        if (accepted_count != 2) $fatal(1,"accepted count mismatch");
        @(negedge clk); mac_valid=0;
        await_commit(e1+D,1);
        await_commit(e2+D,2);
        expected[0]=254*-8 + 3*1 + 6*-3;
        expected[1]=254*7 + 3*-2 + 6*4;
        expected[2]=254*-1 + 3*3 + 6*2;
        expected[3]=127*-8 + 4*1 + 7*-3;
        expected[4]=127*7 + 4*-2 + 7*4;
        expected[5]=127*-1 + 4*3 + 7*2;
        expected[6]=2*-8 + 5*1 + 8*-3;
        expected[7]=2*7 + 5*-2 + 8*4;
        expected[8]=2*-1 + 5*3 + 8*2;
        if (!result_valid) $fatal(1,"final result missing after last scheduled commit");
        consume_results();
        consume_response(1,1);
        if (!quiescent || fault) $fatal(1,"normal completion state incorrect");

        // Cancellation exactly on the edge the previous valid contribution would commit.
        reset_dut();
        request(0,0,1,1);
        send_mac(0,0,{8'd3,8'd128,8'd255},{8'hff,8'h07,8'hf8},e0);
        @(negedge clk); mac_valid=0;
        while (cycle < e0+D-1) tick();
        @(negedge clk); cancel=1;
        tick(); cancel=0;
        if (committed_count!=0 || result_valid || rsp_valid || fault || !quiescent)
            $fatal(1,"cancel-at-due edge leaked commit/output");
        repeat(2) begin tick(); if (result_valid || rsp_valid) $fatal(1,"cancel leaked delayed output"); end
        request(0,0,1,1);
        send_mac(0,0,{8'd3,8'd128,8'd255},{8'hff,8'h07,8'hf8},e0);
        @(negedge clk); mac_valid=0;
        await_commit(e0+D,1);
        if (!result_valid || fault) $fatal(1,"clean restart after cancel failed");

        // Illegal MAC identity on the due edge flushes the old contribution and commit marker.
        reset_dut();
        request(0,0,2,1);
        send_mac(0,0,{8'd3,8'd128,8'd255},{8'hff,8'h07,8'hf8},e0);
        @(negedge clk); mac_valid=0;
        while (cycle < e0+D-1) tick();
        @(negedge clk); mac_slice=0; mac_q=7; mac_tag=32'h51a7; mac_valid=1;
        tick(); mac_valid=0;
        if (!fault || committed_count!=0 || result_valid || rsp_valid || !quiescent)
            $fatal(1,"illegal MAC at due edge leaked commit/output");
        repeat(2) begin tick(); if (result_valid || rsp_valid) $fatal(1,"illegal MAC leaked delayed output"); end
        reset_dut();
        request(0,0,1,1);
        send_mac(0,0,{8'd3,8'd128,8'd255},{8'hff,8'h07,8'hf8},e0);
        @(negedge clk); mac_valid=0;
        await_commit(e0+D,1);
        if (!result_valid || fault) $fatal(1,"clean restart after illegal MAC/reset failed");

        $display("PASS W4 clock pipeline mode=%0d extra=%0d D=%0d cycle=%0d",WEIGHT_MODE,EXTRA,D,cycle);
        $finish;
    end
    initial #200000 $fatal(1,"watchdog mode=%0d extra=%0d",WEIGHT_MODE,EXTRA);
endmodule

module tb_m8_w4_clock_pipeline_mode1_d2;
    tb_m8_w4_clock_pipeline #(.WEIGHT_MODE(1), .EXTRA(1'b0)) test_case();
endmodule
module tb_m8_w4_clock_pipeline_mode1_d3;
    tb_m8_w4_clock_pipeline #(.WEIGHT_MODE(1), .EXTRA(1'b1)) test_case();
endmodule
module tb_m8_w4_clock_pipeline_mode2_d2;
    tb_m8_w4_clock_pipeline #(.WEIGHT_MODE(2), .EXTRA(1'b0)) test_case();
endmodule
module tb_m8_w4_clock_pipeline_mode2_d3;
    tb_m8_w4_clock_pipeline #(.WEIGHT_MODE(2), .EXTRA(1'b1)) test_case();
endmodule
