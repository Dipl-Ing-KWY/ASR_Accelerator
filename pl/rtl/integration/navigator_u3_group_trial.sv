`default_nettype none
// Offline two-work fixed group [BTT17]. The board shell and DMA run separately.
module navigator_u3_group_trial (
    input wire logic clk_compute, rst_compute,
    input wire logic [31:0] s_axi_awaddr,
    input wire logic [2:0] s_axi_awprot,
    input wire logic s_axi_awvalid, output logic s_axi_awready,
    input wire logic [31:0] s_axi_wdata,
    input wire logic [3:0] s_axi_wstrb,
    input wire logic s_axi_wvalid, output logic s_axi_wready,
    output logic [1:0] s_axi_bresp,
    output logic s_axi_bvalid, input wire logic s_axi_bready,
    input wire logic [31:0] s_axi_araddr,
    input wire logic [2:0] s_axi_arprot,
    input wire logic s_axi_arvalid, output logic s_axi_arready,
    output logic [31:0] s_axi_rdata,
    output logic [1:0] s_axi_rresp,
    output logic s_axi_rvalid, input wire logic s_axi_rready,
    input wire logic [63:0] s_axis_tdata,
    input wire logic [7:0] s_axis_tkeep,
    input wire logic s_axis_tlast, s_axis_tvalid,
    output logic s_axis_tready,
    output logic [63:0] m_axis_tdata,
    output logic [7:0] m_axis_tkeep,
    output logic m_axis_tlast, m_axis_tvalid,
    input wire logic m_axis_tready,
    output logic irq
);
    import m6_control_params_pkg::*;
    logic work_req_valid, work_req_ready, work_rsp_valid, work_rsp_ready;
    logic [31:0] work_req_tag, work_req_block_id, work_req_shape_id, work_req_work_id;
    logic [31:0] work_req_expect_in_bytes, work_req_expect_out_bytes;
    logic [31:0] work_rsp_tag, work_rsp_in_bytes, work_rsp_out_bytes;
    logic [31:0] m7_fault_tag, m7_fault_code;
    logic cancel_req, m7_quiescent, m7_fault_valid, m7_in_fire, m7_out_fire;
    logic abort_commit_active, panel_invalidate;
    logic [63:0] panel_job_gen;

    logic [7:0] in_keep_q, out_keep_q;
    logic trial_quiescent;
    // Register the external event lanes before wide M6 counting. The group
    // response follows the last output and one idle cache-clear cycle.
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            m7_in_fire <= 1'b0;
            m7_out_fire <= 1'b0;
            in_keep_q <= '0;
            out_keep_q <= '0;
        end else begin
            m7_in_fire <= s_axis_tvalid && s_axis_tready;
            m7_out_fire <= m_axis_tvalid && m_axis_tready;
            in_keep_q <= s_axis_tkeep;
            out_keep_q <= m_axis_tkeep;
        end
    end
    assign m7_quiescent = trial_quiescent && !m7_in_fire && !m7_out_fire;

    accelerator_control_top #(.REQUIRE_M7_READY_FOR_START(1'b1), .T5_PANEL_CACHE(1'b1)) control (
        .m7_in_keep(in_keep_q), .m7_out_keep(out_keep_q),
        .panel_gen_lo_addr(REG_JOB_GEN_LO), .panel_gen_hi_addr(REG_JOB_GEN_HI),
        .panel_job_last(1'b1), .panel_retire_ok(), .*
    );
    m7_u3_group_trial group_trial (.m7_quiescent(trial_quiescent), .*);
endmodule
`default_nettype wire
