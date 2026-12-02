// AXI memory responder for the generated DataMover. All mutable state resets synchronously.
integer outstanding,physical_bytes,bursts;
logic [31:0] read_addr;
wire arready=rstn && outstanding==0;
wire rvalid=outstanding!=0,rlast=outstanding==1;
wire [63:0] rdata=read_addr>=b_base ? memory_b[(read_addr-b_base)>>3] :
                                       memory_a[(read_addr-a_base)>>3];
wire [31:0] axi_addr=ip.m_axi_mm2s_araddr;
wire [31:0] burst_bytes=(1+ip.m_axi_mm2s_arlen)*8;
wire [31:0] node_k=ffn3 ? 640 : 2432;
integer job_origin;
always @(posedge clk) if(!rstn || start) job_origin<=rstn ? physical_bytes : 0;
wire [31:0] offset_in_node=physical_bytes-job_origin;
wire [31:0] expected_ar=offset_in_node<32*node_k ? a_base+offset_in_node :
                                                    b_base+offset_in_node-32*node_k;
always @(posedge clk) begin
    if (!rstn) begin outstanding<=0;physical_bytes<=0;bursts<=0;read_addr<=0;end
    else begin
        if(ip.m_axi_mm2s_arvalid && arready) begin
            if(axi_addr!==expected_ar || ip.m_axi_mm2s_arsize!==3 || ip.m_axi_mm2s_arburst!==1 ||
               axi_addr[11:0]+burst_bytes>4096 || offset_in_node+burst_bytes>224*node_k)
                $fatal(1,"unexpected physical AR");
            outstanding<=1+ip.m_axi_mm2s_arlen;read_addr<=axi_addr;bursts<=bursts+1;
        end
        if(rvalid && ip.m_axi_mm2s_rready) begin
            outstanding<=outstanding-1;physical_bytes<=physical_bytes+8;read_addr<=read_addr+8;
        end
    end
end
