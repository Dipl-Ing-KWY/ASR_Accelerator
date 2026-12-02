`timescale 1ns/1ps
module tb_matrix_w0_transfer;
    bit clk,rstn,start,cancel,ack;
    bit [31:0] src,dst;
    bit [4:0] beats;
    wire done,offline,rd_cmd_valid,wr_cmd_valid;
    bit rd_cmd_ready,wr_cmd_ready;
    wire [71:0] rd_cmd,wr_cmd;
    bit rd_valid,rd_last;
    bit [63:0] rd_data;
    bit [7:0] rd_keep;
    wire rd_ready,wr_valid,wr_last;
    wire [63:0] wr_data;
    wire [7:0] wr_keep;
    bit wr_ready,rd_sts_valid,wr_sts_valid;
    bit [7:0] rd_sts,wr_sts;
    bit rd_sts_keep,rd_sts_last,wr_sts_keep,wr_sts_last;
    wire rd_sts_ready,wr_sts_ready;
    matrix_w0_transfer dut(.*);
    always #5 clk=!clk;
    task tick; @(negedge clk); endtask
    initial begin
        tick; rstn=1;
        src='h1ff0; dst='h3000; beats=2; start=1; tick; start=0;
        if ({rd_cmd_valid,rd_cmd} !== {1'b1,72'h0500001ff040800010}) $fatal(1,"read CMD");
        rd_cmd_ready=1; tick; rd_cmd_ready=0;
        rd_sts_valid=1; rd_sts='h85; rd_sts_keep=1; rd_sts_last=1;
        rd_valid=1; rd_data=64'h0706050403020100; rd_keep='hff;
        if (!rd_ready || !rd_sts_ready) $fatal(1,"read handshake");
        tick; rd_sts_valid=0; rd_last=1; rd_data=64'h0f0e0d0c0b0a0908;
        tick; rd_valid=0;
        if ({wr_cmd_valid,wr_cmd} !== {1'b1,72'h060000300040800010}) $fatal(1,"write CMD");
        wr_cmd_ready=1; tick; wr_cmd_ready=0;
        repeat(3) begin
            if ({wr_valid,wr_last,wr_keep,wr_data} !== {2'b10,8'hff,64'h0706050403020100})
                $fatal(1,"stalled first beat");
            tick;
        end
        wr_ready=1; tick;
        if ({wr_valid,wr_last,wr_keep,wr_data} !== {2'b11,8'hff,64'h0f0e0d0c0b0a0908})
            $fatal(1,"second beat");
        tick; wr_ready=0;
        repeat(4) begin
            if (done || wr_valid || !wr_sts_ready) $fatal(1,"early retirement");
            tick;
        end
        wr_sts_valid=1; wr_sts='h86; wr_sts_last=1; wr_sts_keep=1;
        tick; wr_sts_valid=0;
        if (!done || offline) $fatal(1,"retirement");
        ack=1; tick; ack=0;
        src='h1ff8; start=1; tick; start=0;
        if (!offline || done || rd_cmd_valid || wr_cmd_valid) $fatal(1,"page crossing");
        src='h1000; start=1; ack=1; tick;
        if (!offline || done || rd_cmd_valid || wr_cmd_valid) $fatal(1,"quarantine");
        // Independent cold-start fixture, never used to release a job lease.
        rstn=0; start=0; ack=0; tick; rstn=1; start=1; tick; start=0;
        cancel=1; tick; cancel=0;
        if (!offline || !rd_cmd_valid || rd_cmd!==72'h050000100040800010)
            $fatal(1,"cancel dropped stalled CMD");
        rd_cmd_ready=1; tick; tick; rd_cmd_ready=0;
        if (done || !offline || wr_cmd_valid) $fatal(1,"cancel launched write");
        rstn=0; tick; rstn=1; start=1; tick; start=0;
        rd_cmd_ready=1; tick; rd_cmd_ready=0;
        rd_sts_valid=1; rd_sts=8'h86; tick; rd_sts_valid=0;
        if (!offline || done || wr_cmd_valid) $fatal(1,"wrong read tag");
        $display("Protection: stalled CMD held on cancel; wrong-tag status isolated");
        $display("W0 PASS: 1 read CMD, 1 write CMD, 16+16 bytes, 3 stalled W cycles, 4 delayed status cycles; crossing rejected");
        $finish;
    end
    initial #1000 $fatal(1,"timeout");
endmodule
