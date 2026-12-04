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
task mm_read(input int addr,output logic [31:0] data);
    @(negedge clk);s_axi_araddr=32'h43c40000+addr;s_axi_arvalid=1;
    @(negedge clk);s_axi_arvalid=0;
    if(!s_axi_rvalid || s_axi_rresp!=0) $fatal(1,"read response addr=%h",addr);
    data=s_axi_rdata;
endtask
task mm_expect(input int addr,data);
    logic [31:0] actual;
    mm_read(addr,actual);
    if(actual!==data) $fatal(1,"read %h actual=%h expected=%h",addr,actual,data);
endtask
task program_job(input int id);
    mm_write(28,id);mm_write(32,generation);mm_write(36,generation>>32);
    mm_write(40,a_base);mm_write(44,b_base);mm_write(48,C_BASE);mm_write(52,za);
endtask

`ifdef MATRIX_FFN3_HOST_REPLAY
logic [31:0] host_descriptor[0:6];
task export_ffn3_identity;
    logic [31:0] id,build_id,config_id,abi;
    integer identity_fd;
    mm_read(0,id);mm_read(4,build_id);mm_read(8,config_id);mm_read(12,abi);
    identity_fd=$fopen("identity.txt","w");if(!identity_fd) $fatal(1,"identity output");
    $fdisplay(identity_fd,"%08x %08x %08x %08x",id,build_id,config_id,abi);
    $fclose(identity_fd);
endtask
task export_ffn3_terminal;
    logic [31:0] status,error_code,node,gen_lo,gen_hi,rd_bytes,wr_bytes,rd_pending,wr_pending;
    integer terminal_fd,ack_fd,c_fd;
    if(irq!==1'b1) $fatal(1,"missing completion IRQ");
    mm_read(20,status);mm_read(24,error_code);mm_read(28,node);
    mm_read(32,gen_lo);mm_read(36,gen_hi);
    mm_read(64,rd_bytes);mm_read(68,wr_bytes);mm_read(72,rd_pending);mm_read(76,wr_pending);
    terminal_fd=$fopen("terminal.txt","w");if(!terminal_fd) $fatal(1,"terminal output");
    $fdisplay(terminal_fd,"%0d %0d %0d %0d %0d %0d %0d %0d",
        {gen_hi,gen_lo},status,error_code,node,rd_bytes,wr_bytes,rd_pending,wr_pending);
    $fclose(terminal_fd);
    if(irq!==1'b1) $fatal(1,"IRQ changed before ACK");
    mm_expect(96,32'h00010001);
    mm_write(16,4);
    mm_read(20,status);
    mm_expect(96,32'h00010000);
    ack_fd=$fopen("ack.txt","w");if(!ack_fd) $fatal(1,"ACK output");
    $fdisplay(ack_fd,"1 %0d %0d",irq,status);$fclose(ack_fd);
    c_fd=$fopen("sim-c.i32le","wb");if(!c_fd) $fatal(1,"private C output");
    for(integer i=0;i<6144;i++)
        $fwrite(c_fd,"%c%c%c%c",private_c[i][7:0],private_c[i][15:8],
                private_c[i][23:16],private_c[i][31:24]);
    $fclose(c_fd);
endtask
`endif
