`default_nettype none
// Offline projection core. The board/BD shell and coordinated reset live outside it.
module navigator_projection_core #(
    parameter bit MAC_PIPELINE = 1'b0,
    parameter bit BROADCAST_OPERANDS = 1'b0,
    parameter bit T5_PANEL_CACHE = 1'b0,
    parameter bit CONTINUOUS_K = 1'b0,
    parameter bit OVERLAP_LOAD = 1'b0,
    parameter bit W4_COMPACT = 1'b0
) (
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
    import p1006_reference_constants::*;
    logic work_req_valid, work_req_ready, work_rsp_valid, work_rsp_ready;
    logic [31:0] work_req_tag, work_req_block_id, work_req_shape_id, work_req_work_id;
    logic [31:0] work_req_expect_in_bytes, work_req_expect_out_bytes;
    logic [31:0] work_rsp_tag, work_rsp_in_bytes, work_rsp_out_bytes;
    logic [31:0] m7_fault_tag, m7_fault_code;
    logic cancel_req, m7_quiescent, m7_fault_valid, m7_in_fire, m7_out_fire, work_active;
    logic abort_commit_active;
    logic [1:0] fault_class;
    logic [31:0] m0, n0;
    logic [15:0] mv, nv, total_k;
    localparam integer OUTPUT_BYTE_W = $clog2(TILE_M*TILE_N*4+1);
    logic [OUTPUT_BYTE_W-1:0] out_bytes;

    assign {m0, n0, mv, nv, total_k} = lookup_projection(work_req_block_id, work_req_shape_id, work_req_work_id);
    assign m7_in_fire = s_axis_tvalid && s_axis_tready;
    assign m7_out_fire = m_axis_tvalid && m_axis_tready;
    assign work_rsp_out_bytes = {{(32-OUTPUT_BYTE_W){1'b0}}, out_bytes};
    assign m7_fault_code = fault_class == 1 ? ERR_M7_INPUT :
                           fault_class == 2 ? ERR_M7_COMPUTE :
                           fault_class == 3 ? ERR_M7_OUTPUT : ERR_M7_UNKNOWN;

    function automatic [3:0] count_keep(input logic [7:0] keep);
        logic [3:0] bytes;
        bytes = '0;
        for (integer lane=0; lane<8; lane=lane+1) bytes = bytes + {3'b0, keep[lane]};
        return bytes;
    endfunction

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            m7_fault_tag <= '0;
            work_rsp_in_bytes <= '0;
            work_active <= 1'b0;
        end else if (work_req_valid && work_req_ready) begin
            m7_fault_tag <= work_req_tag;
            work_rsp_in_bytes <= '0;
            work_active <= 1'b1;
        end else if (cancel_req || (work_rsp_valid && work_rsp_ready)) begin
            work_active <= 1'b0;
        end else if (work_active && m7_in_fire) begin
            work_rsp_in_bytes <= work_rsp_in_bytes + {28'b0, count_keep(s_axis_tkeep)};
        end
    end

    logic [31:0] panel_gen_lo_addr, panel_gen_hi_addr;
    logic [63:0] panel_job_gen;
    logic [3:0] panel_row;
    logic panel_job_last, panel_retire_ok, panel_invalidate;
    logic [1:0] panel_cache_cmd;
    logic [7:0] panel_block_id, panel_shape_id;
    logic [31:0] panel_retire_tag;
    assign panel_job_last = panel_row[3] && panel_row[2];
    assign panel_cache_cmd = panel_row[3] ? panel_row[1:0] : 2'b11;
    assign panel_block_id = work_req_block_id[7:0];
    assign panel_shape_id = work_req_shape_id[7:0];
    assign panel_retire_tag = work_req_tag;
    if (T5_PANEL_CACHE) begin : panel_profile
        m6_t5_cache_rom table_rom (.block_id(work_req_block_id), .shape_id(work_req_shape_id),
                                  .work_id(work_req_work_id), .row(panel_row),
                                  .job_gen_lo_addr(panel_gen_lo_addr), .job_gen_hi_addr(panel_gen_hi_addr));
    end else begin : legacy_profile
        assign panel_row = '0;
        assign panel_gen_lo_addr = '0;
        assign panel_gen_hi_addr = '0;
    end

    accelerator_control_top #(.REQUIRE_M7_READY_FOR_START(1'b1),
                              .T5_PANEL_CACHE(T5_PANEL_CACHE)) control (
        .m7_in_keep(s_axis_tkeep), .m7_out_keep(m_axis_tkeep), .*
    );
    m7_projection_work #(.MAC_PIPELINE(MAC_PIPELINE), .BROADCAST_OPERANDS(BROADCAST_OPERANDS),
                         .T5_PANEL_CACHE(T5_PANEL_CACHE), .CONTINUOUS_K(CONTINUOUS_K),
                         .OVERLAP_LOAD(OVERLAP_LOAD), .W4_COMPACT(W4_COMPACT)) projection (
        .cancel(cancel_req), .work_valid(work_req_valid), .work_ready(work_req_ready),
        .work_tag(work_req_tag), .work_m0(m0), .work_n0(n0), .work_m_valid(mv), .work_n_valid(nv),
        .work_k_total(total_k), .work_rsp_bytes(out_bytes), .fault(m7_fault_valid),
        .quiescent(m7_quiescent), .*
    );
endmodule
`default_nettype wire
