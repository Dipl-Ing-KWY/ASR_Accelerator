`timescale 1ns/1ps
module tb_matrix_w0_extent;
    bit clk,rstn,start,cancel,ack;
    bit [31:0] src,dst;
    bit [31:0] length;
    wire block_start,block_ack,block_done,block_offline;
    wire [31:0] block_src,block_dst;
    wire [4:0] block_beats;
    wire done,offline,rd_cmd_valid,wr_cmd_valid;
    wire rd_cmd_ready,wr_cmd_ready;
    wire [71:0] rd_cmd,wr_cmd;
    wire rd_valid,rd_last;
    wire [63:0] rd_data;
    wire [7:0] rd_keep;
    wire rd_ready,wr_valid,wr_last;
    wire [63:0] wr_data;
    wire [7:0] wr_keep;
    wire wr_ready,rd_sts_valid,wr_sts_valid;
    wire [7:0] rd_sts,wr_sts;
    wire rd_sts_keep,rd_sts_last,wr_sts_keep,wr_sts_last;
    wire rd_sts_ready,wr_sts_ready;
    matrix_w0_extent scheduler(.*);
    matrix_w0_transfer transfer(.start(block_start),.ack(block_ack),.done(block_done),
        .offline(block_offline),.src(block_src),.dst(block_dst),.beats(block_beats),.*);
    always #5 clk=!clk;
    function automatic integer chunk(input integer i);
        case(i)
            0,4: chunk=8;
            1: chunk=16;
            2,3: chunk=128;
            default: chunk=0;
        endcase
    endfunction
    function automatic [63:0] payload(input integer offset);
        for(integer j=0;j<8;j++) payload[8*j+:8]=(offset+j)*13+7;
    endfunction
    integer rc=0,wc=0,rs=0,ws=0,rb=0,wb=0,cycles=0,idle=0;
    integer ro=0,wo=0;
    wire rcmd=rd_cmd_valid&&rd_cmd_ready, wcmd=wr_cmd_valid&&wr_cmd_ready;
    wire rbeat=rd_valid&&rd_ready, wbeat=wr_valid&&wr_ready;
    wire rstatus=rd_sts_valid&&rd_sts_ready, wstatus=wr_sts_valid&&wr_sts_ready;
    always @(posedge clk) if(rstn) begin
        cycles<=cycles+1;
        if (!(rcmd||wcmd||rbeat||wbeat||rstatus||wstatus)) idle<=idle+1;
        if(rcmd) begin
            if(rc!=ws || rd_cmd[63:32]!==32'h1ff8+ro || rd_cmd[22:0]!==chunk(rc))
                $fatal(1,"read span or early tag reuse");
            ro<=ro+chunk(rc); rc<=rc+1;
        end
        if(wcmd) begin
            if(wc+1!=rs || wr_cmd[63:32]!==32'h4fe8+wo || wr_cmd[22:0]!==chunk(wc))
                $fatal(1,"write span or read status");
            wo<=wo+chunk(wc); wc<=wc+1;
        end
        if(rbeat) rb<=rb+8;
        if(wbeat) begin
            if(wr_data!==payload(wb) || wr_keep!==8'hff || wr_last!==(wb+8==wo))
                $fatal(1,"write stream byte/frame mismatch");
            wb<=wb+8;
        end
        if(rstatus) rs<=rs+1;
        if(wstatus) ws<=ws+1;
    end
    bit passed;
    initial begin
        repeat(24) @(negedge clk); rstn=1;
        repeat(24) @(negedge clk); start=1; src='h1ff8; dst='h4fe8; length=288;
        @(negedge clk); start=0; src=0; dst=0; length=0;
        wait(done || offline); @(negedge clk);
        if(offline || rc!=5 || wc!=5 || rs!=5 || ws!=5 || rb!=288 || wb!=288)
            $fatal(1,"terminal counts");
        $display("EXTENT_288_DONE cmds=%0d/%0d sts=%0d/%0d bytes=%0d/%0d cycles_since_start=%0d idle=%0d",rc,wc,rs,ws,rb,wb,cycles-24,idle-24);
        ack=1; @(negedge clk); ack=0;
`ifndef ACTUAL_IP
        // Second submission: cancel after first block retires, before issuing the next.
        rc=0;wc=0;rs=0;ws=0;rb=0;wb=0;ro=0;wo=0;
        src='h1ff8; dst='h4fe8; length=288; start=1;
        @(negedge clk); start=0; wait(block_done); @(negedge clk); cancel=1;
        @(negedge clk); cancel=0; start=1; ack=1;
        repeat(10) @(negedge clk);
        if(!offline || done || rc!=1 || wc!=1) $fatal(1,"cancel dispatched more work");
        $display("EXTENT_CANCEL_ISOLATED");
`endif
        passed=1; $finish;
    end
    initial #100000 $fatal(1,"timeout");
`ifdef ACTUAL_IP
    `include "matrix_w0_axi_slave.svh"
    `include "matrix_mover_binding.svh"
`else
    integer read_left=0,write_left=0,read_offset=0;
    bit rstsv,wstsv;
    assign rd_cmd_ready=1; assign wr_cmd_ready=1;
    assign rd_valid=read_left!=0; assign rd_keep='1; assign rd_last=read_left==8;
    assign rd_data=payload(read_offset); assign wr_ready=1;
    assign rd_sts_valid=rstsv; assign wr_sts_valid=wstsv;
    assign rd_sts='h85; assign wr_sts='h86;
    assign rd_sts_keep=1; assign rd_sts_last=1; assign wr_sts_keep=1; assign wr_sts_last=1;
    always @(posedge clk) begin
        if(rcmd) begin read_left<=rd_cmd[22:0]; read_offset<=rd_cmd[63:32]-'h1ff8; end
        if(rbeat) begin read_offset<=read_offset+8; read_left<=read_left-8; if(rd_last) rstsv<=1; end
        if(rstatus) rstsv<=0;
        if(wcmd) write_left<=wr_cmd[22:0];
        if(wbeat) begin write_left<=write_left-8; if(write_left==8) wstsv<=1; end
        if(wstatus) wstsv<=0;
    end
`endif
endmodule
