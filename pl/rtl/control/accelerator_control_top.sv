`default_nettype none
module accelerator_control_top #(
    parameter bit REQUIRE_M7_READY_FOR_START = 1'b0,
    parameter bit T5_PANEL_CACHE = 1'b0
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
    output logic work_req_valid, input wire logic work_req_ready,
    output logic [31:0] work_req_tag, work_req_block_id, work_req_shape_id, work_req_work_id,
    output logic [31:0] work_req_expect_in_bytes, work_req_expect_out_bytes,
    input wire logic work_rsp_valid, output logic work_rsp_ready,
    input wire logic [31:0] work_rsp_tag, work_rsp_in_bytes, work_rsp_out_bytes,
    input wire logic m7_fault_valid,
    input wire logic [31:0] m7_fault_tag, m7_fault_code,
    output logic cancel_req, input wire logic m7_quiescent,
    input wire logic m7_in_fire, m7_out_fire,
    input wire logic [m6_control_params_pkg::STREAM_KEEP_WIDTH-1:0] m7_in_keep, m7_out_keep,
    output logic irq, abort_commit_active,
    input wire logic [31:0] panel_gen_lo_addr, panel_gen_hi_addr,
    input wire logic panel_job_last,
    output logic [63:0] panel_job_gen,
    output logic panel_retire_ok, panel_invalidate
);
    import m6_control_params_pkg::*;
    logic wr_commit, rd_capture;
    logic [31:0] wr_addr, wr_data, rd_addr, rd_data;
    logic [3:0] wr_strb;
    logic [1:0] wr_resp, rd_resp;
    logic start, abort, busy, start_allowed, read_cycles_lo;
    logic [2:0] clear_mask, irq_enable, irq_status;
    logic [31:0] block_id, shape_id, work_id, host_tag, expect_in_bytes, expect_out_bytes;
    logic [31:0] in_bytes, out_bytes, in_bytes_next, out_bytes_next, cycles_lo, cycles_hi_snapshot;
    logic [31:0] error_code, error_tag;
    logic in_overflow, out_overflow, cycle_overflow;
    logic validate_req, validate_cancel, validate_rsp, validate_ok, validate_pending;
    logic [31:0] validate_code;
    logic done_set, error_set, aborted_set;
    logic [31:0] fault_code, fault_tag;

    logic [63:0] panel_generation;
    logic panel_rebind, panel_drop_binding;

    assign abort_commit_active = busy && abort;
    assign panel_retire_ok = T5_PANEL_CACHE && done_set;
    assign panel_drop_binding = T5_PANEL_CACHE && (abort || error_set || (done_set && panel_job_last));
    // Response-derived errors revoke the binding above. STOPPING conveys
    // their cancellation without driving a combinational response loop.
    assign panel_invalidate = T5_PANEL_CACHE && (abort || cancel_req || panel_rebind);
    always_ff @(posedge clk_compute)
        if (rst_compute)
            panel_job_gen <= 0;
        else if (T5_PANEL_CACHE && start)
            panel_job_gen <= panel_generation;

    axil_frontend frontend (.*);
    register_file #(.IP_ID(IP_ID), .ABI_VERSION(ABI_VERSION), .BUILD_ID(BUILD_ID), .CONFIG_ID(CONFIG_ID),
                    .T5_PANEL_CACHE(T5_PANEL_CACHE)) registers (
        .clk_compute, .rst_compute, .wr_commit, .wr_addr, .wr_data, .wr_strb, .wr_resp,
        .rd_capture, .rd_addr, .rd_data, .rd_resp, .busy, .start_allowed, .irq_status,
        .active_tag(work_req_tag), .in_bytes, .out_bytes, .error_code, .cycles_lo, .cycles_hi_snapshot,
        .start, .abort, .clear_mask, .irq_enable, .read_cycles_lo,
        .block_id, .shape_id, .work_id, .host_tag, .expect_in_bytes, .expect_out_bytes,
        .panel_gen_lo_addr, .panel_gen_hi_addr, .panel_drop_binding, .panel_generation, .panel_rebind
    );
    control_counters #(.KEEP_WIDTH(STREAM_KEEP_WIDTH)) counters (
        .clk_compute, .rst_compute, .start, .busy, .count_enable(busy || irq_status[1] || irq_status[2]),
        .in_fire(m7_in_fire), .out_fire(m7_out_fire), .in_keep(m7_in_keep), .out_keep(m7_out_keep),
        .read_cycles_lo, .in_bytes, .out_bytes, .in_bytes_next, .out_bytes_next,
        .cycles_lo, .cycles_hi_snapshot, .in_overflow, .out_overflow, .cycle_overflow
    );
    work_validator #(.L_VALIDATE(L_VALIDATE)) validator (
        .clk_compute, .rst_compute, .validate_req, .cancel(validate_cancel),
        .block_id(work_req_block_id), .shape_id(work_req_shape_id), .work_id(work_req_work_id),
        .expect_in_bytes(work_req_expect_in_bytes), .expect_out_bytes(work_req_expect_out_bytes),
        .validate_rsp, .validate_ok, .pending(validate_pending), .validate_code
    );
    work_sequencer #(.REQUIRE_M7_READY_FOR_START(REQUIRE_M7_READY_FOR_START)) sequencer (
        .clk_compute, .rst_compute, .start, .abort, .block_id, .shape_id, .work_id, .host_tag,
        .expect_in_bytes, .expect_out_bytes, .irq_status, .clear_mask, .start_allowed, .busy,
        .validate_req, .validate_cancel, .validate_rsp, .validate_ok, .validate_pending, .validate_code,
        .active_tag(work_req_tag), .active_block(work_req_block_id), .active_shape(work_req_shape_id),
        .active_work(work_req_work_id), .active_in(work_req_expect_in_bytes), .active_out(work_req_expect_out_bytes),
        .work_req_valid, .work_req_ready, .work_rsp_valid, .work_rsp_ready,
        .work_rsp_tag, .work_rsp_in_bytes, .work_rsp_out_bytes, .in_bytes_next, .out_bytes_next,
        .m7_fault_valid, .m7_fault_tag, .m7_fault_code, .in_overflow, .out_overflow, .cycle_overflow,
        .m7_quiescent, .cancel_req, .done_set, .error_set, .aborted_set, .fault_code, .fault_tag
    );
    event_irq events (
        .clk_compute, .rst_compute, .start, .clear_mask, .irq_enable,
        .done_set, .error_set, .aborted_set, .fault_code, .fault_tag,
        .irq_status, .error_code, .error_tag, .irq
    );
endmodule
`default_nettype wire
