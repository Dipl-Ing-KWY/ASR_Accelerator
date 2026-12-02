// AXI-Lite master on the experimental peripheral's decoded aperture.
bit [31:0] s_axi_awaddr,s_axi_wdata,s_axi_araddr;
bit [3:0] s_axi_wstrb=15;
bit [2:0] s_axi_awprot,s_axi_arprot;
bit s_axi_awvalid,s_axi_wvalid,s_axi_arvalid,s_axi_bready=1,s_axi_rready=1;
wire s_axi_awready,s_axi_wready,s_axi_arready,s_axi_bvalid,s_axi_rvalid,irq;
wire [1:0] s_axi_bresp,s_axi_rresp;
wire [31:0] s_axi_rdata;
task mm_write(input int addr,data,input int expected=0);
    @(negedge clk);s_axi_awaddr=32'h43c40000+addr;s_axi_awvalid=1;
    @(negedge clk);s_axi_awvalid=0;s_axi_wdata=data;s_axi_wvalid=1;
    @(negedge clk);s_axi_wvalid=0;
    wait(s_axi_bvalid);if(s_axi_bresp!==expected[1:0]) $fatal(1,"BRESP addr=%h",addr);
    @(negedge clk);
endtask
task mm_expect(input int addr,data);
    @(negedge clk);s_axi_araddr=32'h43c40000+addr;s_axi_arvalid=1;
    @(negedge clk);s_axi_arvalid=0;
    if(!s_axi_rvalid || s_axi_rresp!=0 || s_axi_rdata!==data)
        $fatal(1,"read %h actual=%h expected=%h",addr,s_axi_rdata,data);
endtask
task program_job(input int id);
    mm_write(28,id);mm_write(32,generation);mm_write(36,generation>>32);
    mm_write(40,a_base);mm_write(44,b_base);mm_write(48,C_BASE);mm_write(52,za);
endtask
