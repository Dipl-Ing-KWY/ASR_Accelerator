`default_nettype none

// Board interface shared by the synthetic and fixed-projection fixtures.
module navigator_m6_joint_probe #(
    parameter [31:0] AXIL_BASE_ADDR = 32'h0,
    parameter [31:0] FIXTURE_ID = 32'h0,
    parameter PROJECTION_REPLAY = 0,
    parameter T5_PANEL_CACHE = 0,
    parameter OVERLAP_LOAD = 0
) (
    (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 clk_compute CLK" *)
    (* X_INTERFACE_PARAMETER = "XIL_INTERFACENAME clk_compute, ASSOCIATED_BUSIF S_AXI:S_AXIS:M_AXIS, ASSOCIATED_RESET rst_compute" *)
    input  wire        clk_compute,
    (* X_INTERFACE_INFO = "xilinx.com:signal:reset:1.0 rst_compute RST" *)
    (* X_INTERFACE_PARAMETER = "XIL_INTERFACENAME rst_compute, POLARITY ACTIVE_HIGH" *)
    input  wire        rst_compute,
    input  wire        local_reset,
    output wire [31:0] probe_status,
    (* X_INTERFACE_INFO = "xilinx.com:signal:interrupt:1.0 irq INTERRUPT" *)
    (* X_INTERFACE_PARAMETER = "XIL_INTERFACENAME irq, SENSITIVITY LEVEL_HIGH" *)
    output wire        irq,

    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI AWADDR" *)
    (* X_INTERFACE_PARAMETER = "XIL_INTERFACENAME S_AXI, PROTOCOL AXI4LITE, ADDR_WIDTH 32, DATA_WIDTH 32" *)
    input  wire [31:0] s_axi_awaddr,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI AWPROT" *)
    input  wire [2:0]  s_axi_awprot,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI AWVALID" *)
    input  wire        s_axi_awvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI AWREADY" *)
    output wire        s_axi_awready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI WDATA" *)
    input  wire [31:0] s_axi_wdata,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI WSTRB" *)
    input  wire [3:0]  s_axi_wstrb,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI WVALID" *)
    input  wire        s_axi_wvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI WREADY" *)
    output wire        s_axi_wready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI BRESP" *)
    output wire [1:0]  s_axi_bresp,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI BVALID" *)
    output wire        s_axi_bvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI BREADY" *)
    input  wire        s_axi_bready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI ARADDR" *)
    input  wire [31:0] s_axi_araddr,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI ARPROT" *)
    input  wire [2:0]  s_axi_arprot,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI ARVALID" *)
    input  wire        s_axi_arvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI ARREADY" *)
    output wire        s_axi_arready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI RDATA" *)
    output wire [31:0] s_axi_rdata,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI RRESP" *)
    output wire [1:0]  s_axi_rresp,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI RVALID" *)
    output wire        s_axi_rvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI RREADY" *)
    input  wire        s_axi_rready,

    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 S_AXIS TDATA" *)
    input  wire [63:0] s_axis_tdata,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 S_AXIS TKEEP" *)
    input  wire [7:0]  s_axis_tkeep,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 S_AXIS TLAST" *)
    input  wire        s_axis_tlast,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 S_AXIS TVALID" *)
    input  wire        s_axis_tvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 S_AXIS TREADY" *)
    output wire        s_axis_tready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 M_AXIS TDATA" *)
    output wire [63:0] m_axis_tdata,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 M_AXIS TKEEP" *)
    output wire [7:0]  m_axis_tkeep,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 M_AXIS TLAST" *)
    output wire        m_axis_tlast,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 M_AXIS TVALID" *)
    output wire        m_axis_tvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 M_AXIS TREADY" *)
    input  wire        m_axis_tready
);
    wire reset_local = rst_compute | local_reset;
    assign probe_status = {FIXTURE_ID[31:1], local_reset};

    generate if (PROJECTION_REPLAY) begin : projection_replay
    navigator_projection_core #(.T5_PANEL_CACHE(T5_PANEL_CACHE), .OVERLAP_LOAD(OVERLAP_LOAD)) core (
        .clk_compute(clk_compute), .rst_compute(reset_local), .irq(irq),
        .s_axi_awaddr(s_axi_awaddr - AXIL_BASE_ADDR), .s_axi_awprot(s_axi_awprot),
        .s_axi_awvalid(s_axi_awvalid), .s_axi_awready(s_axi_awready),
        .s_axi_wdata(s_axi_wdata), .s_axi_wstrb(s_axi_wstrb), .s_axi_wvalid(s_axi_wvalid), .s_axi_wready(s_axi_wready),
        .s_axi_bresp(s_axi_bresp), .s_axi_bvalid(s_axi_bvalid), .s_axi_bready(s_axi_bready),
        .s_axi_araddr(s_axi_araddr - AXIL_BASE_ADDR), .s_axi_arprot(s_axi_arprot),
        .s_axi_arvalid(s_axi_arvalid), .s_axi_arready(s_axi_arready),
        .s_axi_rdata(s_axi_rdata), .s_axi_rresp(s_axi_rresp), .s_axi_rvalid(s_axi_rvalid), .s_axi_rready(s_axi_rready),
        .s_axis_tdata(s_axis_tdata), .s_axis_tkeep(s_axis_tkeep), .s_axis_tlast(s_axis_tlast),
        .s_axis_tvalid(s_axis_tvalid), .s_axis_tready(s_axis_tready),
        .m_axis_tdata(m_axis_tdata), .m_axis_tkeep(m_axis_tkeep), .m_axis_tlast(m_axis_tlast),
        .m_axis_tvalid(m_axis_tvalid), .m_axis_tready(m_axis_tready)
    );
    end else begin : synthetic_probe
    wire work_req_valid, work_req_ready, work_rsp_valid, work_rsp_ready;
    wire [31:0] work_req_tag, work_req_block_id, work_req_shape_id, work_req_work_id;
    wire [31:0] work_req_expect_in_bytes, work_req_expect_out_bytes;
    wire [31:0] work_rsp_tag, work_rsp_in_bytes, work_rsp_out_bytes;
    wire cancel_req, m7_quiescent, m7_fault_valid, m7_in_fire, m7_out_fire;
    wire [31:0] m7_fault_tag, m7_fault_code;
    wire [7:0] m7_in_keep, m7_out_keep;

    accelerator_control_top control (
        .clk_compute(clk_compute), .rst_compute(reset_local),
        .s_axi_awaddr(s_axi_awaddr - AXIL_BASE_ADDR), .s_axi_awprot(s_axi_awprot),
        .s_axi_awvalid(s_axi_awvalid), .s_axi_awready(s_axi_awready),
        .s_axi_wdata(s_axi_wdata), .s_axi_wstrb(s_axi_wstrb), .s_axi_wvalid(s_axi_wvalid), .s_axi_wready(s_axi_wready),
        .s_axi_bresp(s_axi_bresp), .s_axi_bvalid(s_axi_bvalid), .s_axi_bready(s_axi_bready),
        .s_axi_araddr(s_axi_araddr - AXIL_BASE_ADDR), .s_axi_arprot(s_axi_arprot),
        .s_axi_arvalid(s_axi_arvalid), .s_axi_arready(s_axi_arready),
        .s_axi_rdata(s_axi_rdata), .s_axi_rresp(s_axi_rresp), .s_axi_rvalid(s_axi_rvalid), .s_axi_rready(s_axi_rready),
        .work_req_valid(work_req_valid), .work_req_ready(work_req_ready),
        .work_req_tag(work_req_tag), .work_req_block_id(work_req_block_id),
        .work_req_shape_id(work_req_shape_id), .work_req_work_id(work_req_work_id),
        .work_req_expect_in_bytes(work_req_expect_in_bytes), .work_req_expect_out_bytes(work_req_expect_out_bytes),
        .work_rsp_valid(work_rsp_valid), .work_rsp_ready(work_rsp_ready),
        .work_rsp_tag(work_rsp_tag), .work_rsp_in_bytes(work_rsp_in_bytes), .work_rsp_out_bytes(work_rsp_out_bytes),
        .cancel_req(cancel_req), .m7_quiescent(m7_quiescent), .m7_fault_valid(m7_fault_valid),
        .m7_fault_tag(m7_fault_tag), .m7_fault_code(m7_fault_code), .irq(irq),
        .m7_in_fire(m7_in_fire), .m7_in_keep(m7_in_keep), .m7_out_fire(m7_out_fire), .m7_out_keep(m7_out_keep)
    );

    m6_joint_axis_stub axis_stub (
        .clk_compute(clk_compute), .rst_compute(reset_local),
        .work_req_valid(work_req_valid), .work_req_ready(work_req_ready),
        .work_req_tag(work_req_tag), .work_req_block_id(work_req_block_id),
        .work_req_shape_id(work_req_shape_id), .work_req_work_id(work_req_work_id),
        .work_req_expect_in_bytes(work_req_expect_in_bytes), .work_req_expect_out_bytes(work_req_expect_out_bytes),
        .work_rsp_valid(work_rsp_valid), .work_rsp_ready(work_rsp_ready),
        .work_rsp_tag(work_rsp_tag), .work_rsp_in_bytes(work_rsp_in_bytes), .work_rsp_out_bytes(work_rsp_out_bytes),
        .cancel_req(cancel_req), .m7_quiescent(m7_quiescent), .m7_fault_valid(m7_fault_valid),
        .m7_fault_tag(m7_fault_tag), .m7_fault_code(m7_fault_code),
        .m7_in_fire(m7_in_fire), .m7_in_keep(m7_in_keep), .m7_out_fire(m7_out_fire), .m7_out_keep(m7_out_keep),
        .s_axis_tdata(s_axis_tdata), .s_axis_tkeep(s_axis_tkeep), .s_axis_tlast(s_axis_tlast),
        .s_axis_tvalid(s_axis_tvalid), .s_axis_tready(s_axis_tready),
        .m_axis_tdata(m_axis_tdata), .m_axis_tkeep(m_axis_tkeep), .m_axis_tlast(m_axis_tlast),
        .m_axis_tvalid(m_axis_tvalid), .m_axis_tready(m_axis_tready)
    );
    end endgenerate
endmodule

`default_nettype wire
