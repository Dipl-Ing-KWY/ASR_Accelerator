// One outstanding burst per direction. W backpressures until AW acceptance.
integer ar_count, aw_count, ax_read, ax_write;
integer ar_addr, aw_addr, nr, nw;
logic bvalid;
wire arready=rstn && nr==0;
wire [63:0] rdata=payload(ar_addr-'h1ff8);
wire rvalid=nr!=0, rlast=nr==1, wready=nw!=0, awready=nw==0&&!bvalid;
always @(posedge clk) if(!rstn) begin
    ar_count<=0; aw_count<=0; ax_read<=0; ax_write<=0;
    ar_addr<=0; aw_addr<=0; nr<=0; nw<=0; bvalid<=0;
end else begin
    if(ip.m_axi_mm2s_arvalid && arready) begin
        if(ip.m_axi_mm2s_araddr!==32'h1ff8+ax_read ||
           ip.m_axi_mm2s_arsize!==3 || ip.m_axi_mm2s_arburst!==1 ||
           ((ip.m_axi_mm2s_araddr&4095)+8*(1+ip.m_axi_mm2s_arlen)>4096))
            $fatal(1,"invalid physical AR");
        ar_addr<=ip.m_axi_mm2s_araddr; nr<=1+ip.m_axi_mm2s_arlen; ar_count<=ar_count+1;
    end
    if(rvalid && ip.m_axi_mm2s_rready) begin nr<=nr-1; ar_addr<=ar_addr+8; ax_read<=ax_read+8; end
    if(ip.m_axi_s2mm_awvalid && awready) begin
        if(ip.m_axi_s2mm_awaddr!==32'h4fe8+ax_write || ip.m_axi_s2mm_awsize!==3 ||
           ip.m_axi_s2mm_awburst!==1 ||
           ((ip.m_axi_s2mm_awaddr&4095)+8*(1+ip.m_axi_s2mm_awlen)>4096))
            $fatal(1,"invalid physical AW");
        aw_addr<=ip.m_axi_s2mm_awaddr; nw<=1+ip.m_axi_s2mm_awlen; aw_count<=aw_count+1;
    end
    if(ip.m_axi_s2mm_wvalid && wready) begin
        if(ip.m_axi_s2mm_wdata!==payload(aw_addr-'h4fe8) ||
           ip.m_axi_s2mm_wlast!==(nw==1) || ip.m_axi_s2mm_wstrb!==8'hff)
            $fatal(1,"physical write mismatch");
        nw<=nw-1; aw_addr<=aw_addr+8; ax_write<=ax_write+8;
        if(nw==1) bvalid<=1;
    end
    if(bvalid && ip.m_axi_s2mm_bready) bvalid<=0;
    if(done) begin
        if(ax_read!=288 || ax_write!=288 || nr || nw || bvalid) $fatal(1,"physical retirement");
        $display("REAL_IP_EXTENT_RETIRED AR=%0d AW=%0d R=%0d W=%0d",ar_count,aw_count,ax_read,ax_write);
    end
end
