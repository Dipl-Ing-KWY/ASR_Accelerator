// Independent AXI slave. WREADY waits for an accepted AW. One burst outstanding.
localparam logic [31:0] C_BASE=32'h401ff8;
wire c_ready,job_done,c_offline;
wire c_cmd_valid,c_cmd_ready,wr_valid,wr_ready,wr_last,c_sts_valid,c_sts_ready,c_sts_last,c_sts_keep;
wire [71:0] c_cmd;
wire [63:0] wr_data;
wire [7:0] wr_keep,c_sts;
integer remaining,b_delay,write_bytes,aw_count,b_count,writes,short_cmds,status_count;
logic [31:0] write_addr;
bit [3071:0] seen_beats;
logic bvalid;
wire awready=rstn && remaining==0 && b_delay==0 && !bvalid;
wire wready=rstn && remaining!=0;
wire [31:0] awaddr=ip.m_axi_s2mm_awaddr;
wire [31:0] size_bytes=(1+ip.m_axi_s2mm_awlen)*8;
matrix_w0_projection full_path(.input_done(done),.input_offline(offline),
    .c_base(C_BASE),.result_ready(c_ready),.result_value(value),.result_row(rr),.result_col(cc),
    .done(job_done),.offline(c_offline),.*);
always @(posedge clk) begin
    if(!rstn || start) begin
        remaining<=0;b_delay<=0;bvalid<=0;write_bytes<=0;aw_count<=0;b_count<=0;
        writes<=0;short_cmds<=0;status_count<=0;write_addr<=0;
        seen_beats='0;
    end else begin
        if(c_cmd_valid && c_cmd_ready) begin
            writes<=writes+1;
            if(c_cmd[22:0]<64) short_cmds<=short_cmds+1;
        end
        if(c_sts_valid && c_sts_ready) begin
            if(c_sts!==8'h86 || !c_sts_last || !c_sts_keep || b_count!=aw_count)
                $fatal(1,"early or invalid S2MM status");
            status_count<=status_count+1;
        end
        if(ip.m_axi_s2mm_awvalid && awready) begin
            if(ip.m_axi_s2mm_awsize!==3 || ip.m_axi_s2mm_awburst!==1 || awaddr[2:0]!==0 ||
               awaddr<C_BASE || awaddr>=C_BASE+24576 || awaddr-C_BASE+size_bytes>24576 ||
               awaddr[11:0]+size_bytes>4096) $fatal(1,"physical AW span");
            write_addr<=awaddr-C_BASE;remaining<=size_bytes;aw_count<=aw_count+1;
        end
        if(ip.m_axi_s2mm_wvalid && wready) begin
            if(ip.m_axi_s2mm_wstrb!==8'hff || ip.m_axi_s2mm_wlast!==(remaining==8) ||
               seen_beats[write_addr[14:3]]) $fatal(1,"physical W");
            if(ip.m_axi_s2mm_wdata !== {gold[write_addr[14:2]+1],gold[write_addr[14:2]]})
                $fatal(1,"private C physical WDATA mismatch offset %d",write_addr);
            seen_beats[write_addr[14:3]]=1;
            write_addr<=write_addr+8;remaining<=remaining-8;write_bytes<=write_bytes+8;
            if(remaining==8) b_delay<=write_bytes==24568 ? 32 : 1;
        end
        if(b_delay!=0) begin
            b_delay<=b_delay-1;
            if(b_delay==1) bvalid<=1;
        end
        if(bvalid && ip.m_axi_s2mm_bready) begin bvalid<=0;b_count<=b_count+1;end
        if(job_done && (write_bytes!=24576 || !done || aw_count!=b_count ||
           status_count!=390 || writes!=390 || b_delay || bvalid)) $fatal(1,"early C publication");
    end
end
