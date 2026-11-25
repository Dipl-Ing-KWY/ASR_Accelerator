`default_nettype none

// Single-entry AXI-Lite channels, all in the compute clock domain.
module axil_frontend (
    input wire logic        clk_compute,
    input wire logic        rst_compute,
    input wire logic [31:0] s_axi_awaddr,
    input wire logic [2:0]  s_axi_awprot,
    input wire logic        s_axi_awvalid,
    output logic        s_axi_awready,
    input wire logic [31:0] s_axi_wdata,
    input wire logic [3:0]  s_axi_wstrb,
    input wire logic        s_axi_wvalid,
    output logic        s_axi_wready,
    output logic [1:0]  s_axi_bresp,
    output logic        s_axi_bvalid,
    input wire logic        s_axi_bready,
    input wire logic [31:0] s_axi_araddr,
    input wire logic [2:0]  s_axi_arprot,
    input wire logic        s_axi_arvalid,
    output logic        s_axi_arready,
    output logic [31:0] s_axi_rdata,
    output logic [1:0]  s_axi_rresp,
    output logic        s_axi_rvalid,
    input wire logic        s_axi_rready,
    output logic        wr_commit,
    output logic [31:0] wr_addr,
    output logic [31:0] wr_data,
    output logic [3:0]  wr_strb,
    input wire logic [1:0]  wr_resp,
    output logic        rd_capture,
    output logic [31:0] rd_addr,
    input wire logic [31:0] rd_data,
    input wire logic [1:0]  rd_resp
);
    logic aw_full_q, w_full_q;
    logic [31:0] awaddr_q, wdata_q;
    logic [3:0] wstrb_q;

    assign s_axi_awready = !rst_compute && !aw_full_q && !s_axi_bvalid;
    assign s_axi_wready  = !rst_compute && !w_full_q && !s_axi_bvalid;
    assign s_axi_arready = !rst_compute && !s_axi_rvalid;
    assign wr_commit = !rst_compute && aw_full_q && w_full_q && !s_axi_bvalid;
    assign wr_addr = awaddr_q;
    assign wr_data = wdata_q;
    assign wr_strb = wstrb_q;
    assign rd_capture = s_axi_arvalid && s_axi_arready;
    assign rd_addr = s_axi_araddr;

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            aw_full_q <= 1'b0;
            w_full_q <= 1'b0;
            awaddr_q <= 32'b0;
            wdata_q <= 32'b0;
            wstrb_q <= 4'b0;
            s_axi_bvalid <= 1'b0;
            s_axi_bresp <= 2'b0;
            s_axi_rvalid <= 1'b0;
            s_axi_rdata <= 32'b0;
            s_axi_rresp <= 2'b0;
        end else begin
            if (s_axi_awvalid && s_axi_awready) begin
                aw_full_q <= 1'b1;
                awaddr_q <= s_axi_awaddr;
            end
            if (s_axi_wvalid && s_axi_wready) begin
                w_full_q <= 1'b1;
                wdata_q <= s_axi_wdata;
                wstrb_q <= s_axi_wstrb;
            end
            if (wr_commit) begin
                aw_full_q <= 1'b0;
                w_full_q <= 1'b0;
                s_axi_bvalid <= 1'b1;
                s_axi_bresp <= wr_resp;
            end else if (s_axi_bvalid && s_axi_bready) begin
                s_axi_bvalid <= 1'b0;
            end
            if (rd_capture) begin
                s_axi_rvalid <= 1'b1;
                s_axi_rdata <= rd_data;
                s_axi_rresp <= rd_resp;
            end else if (s_axi_rvalid && s_axi_rready) begin
                s_axi_rvalid <= 1'b0;
            end
        end
    end
    // AXI protection attributes are accepted and ignored by this profile.
    wire unused_prot = ^{s_axi_awprot, s_axi_arprot};
endmodule

`default_nettype wire
