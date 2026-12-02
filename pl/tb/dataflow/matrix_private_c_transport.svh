// Independent byte-addressed transport scoreboard for the private C allocation.
localparam logic [31:0] C_BASE=32'h401ff8;
wire c_ready,cv,wv,wl,sr,job_done,c_offline;
wire [71:0] cw;
wire [63:0] wd;
wire [7:0] wk;
integer write_addr,remaining,delay_b,writes,short_cmds,write_bytes;
logic [31:0] private_c[6144];
bit seen[6144];
wire data_accept=cycles%7!=0;
matrix_w0_projection full_path(.input_done(done),.input_offline(offline),
    .c_base(C_BASE),.result_ready(c_ready),.result_value(value),.result_row(rr),.result_col(cc),
    .c_cmd_valid(cv),.c_cmd_ready(1'b1),.c_cmd(cw),.wr_valid(wv),.wr_ready(data_accept),
    .wr_data(wd),.wr_last(wl),.wr_keep(wk),.c_sts_valid(delay_b==1),
    .c_sts_last(1'b1),.c_sts_keep(1'b1),.c_sts(8'h86),.c_sts_ready(sr),
    .done(job_done),.offline(c_offline),.*);
always @(posedge clk) begin
    if(!rstn || start) begin
        remaining<=0;delay_b<=0;writes<=0;short_cmds<=0;write_bytes<=0;
        for(integer i=0;i<6144;i++) seen[i]=0;
    end else begin
        if(cv) begin
            if(remaining || delay_b || cw[71:64]!=6 || cw[31:23]!=9'h081 ||
               !cw[22:0] || cw[22:0]>64 || cw[22:0]+cw[43:32]>4096 ||
               cw[63:32]<C_BASE || cw[63:32]-C_BASE+cw[22:0]>24576) $fatal(1,"C command");
            write_addr<=cw[63:32]-C_BASE;remaining<=cw[22:0];writes<=writes+1;
            if(cw[22:0]<64) short_cmds<=short_cmds+1;
        end
        if(wv && data_accept) begin
            if(remaining<8 || wl!=(remaining==8) || wk!=255 || seen[write_addr/4]) $fatal(1,"C data");
            private_c[write_addr/4]<=wd[31:0];private_c[write_addr/4+1]<=wd[63:32];
            seen[write_addr/4]=1;seen[write_addr/4+1]=1;
            write_bytes<=write_bytes+8;remaining<=remaining-8;write_addr<=write_addr+8;
            if(wl) delay_b<=write_bytes==24568 ? 32 : 2;
        end
        if(delay_b>1 || (delay_b==1 && sr)) delay_b<=delay_b-1;
        if(job_done && (delay_b || write_bytes!=24576 || !done)) $fatal(1,"early completion");
    end
end
