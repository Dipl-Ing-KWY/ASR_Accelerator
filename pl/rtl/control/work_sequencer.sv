`default_nettype none
module work_sequencer #(
    parameter bit REQUIRE_M7_READY_FOR_START = 1'b0
) (
    input wire logic clk_compute, rst_compute,
    input wire logic start, abort,
    input wire logic [31:0] block_id, shape_id, work_id, host_tag, expect_in_bytes, expect_out_bytes,
    input wire logic [2:0] irq_status, clear_mask,
    output logic start_allowed, busy,
    output logic validate_req, validate_cancel,
    input wire logic validate_rsp, validate_ok, validate_pending,
    input wire logic [31:0] validate_code,
    output logic [31:0] active_tag, active_block, active_shape, active_work, active_in, active_out,
    output logic work_req_valid,
    input wire logic work_req_ready,
    input wire logic work_rsp_valid,
    output logic work_rsp_ready,
    input wire logic [31:0] work_rsp_tag, work_rsp_in_bytes, work_rsp_out_bytes,
    input wire logic [31:0] in_bytes_next, out_bytes_next,
    input wire logic m7_fault_valid,
    input wire logic [31:0] m7_fault_tag, m7_fault_code,
    input wire logic in_overflow, out_overflow, cycle_overflow, m7_quiescent,
    output logic cancel_req,
    output logic done_set, error_set, aborted_set,
    output logic [31:0] fault_code, fault_tag
);
    import m6_control_params_pkg::*;
    typedef enum logic [2:0] {IDLE, VALIDATE, ISSUE, RUN, STOPPING, TERMINAL} state_t;
    state_t state_q;
    logic validate_sent_q, stop_error_q, success_pending_q;
    logic response_bad, validation_bad, observed_error, unexpected_response;
    logic response_fire, response_tag_bad, response_in_bad, response_out_bad;
    assign busy = (state_q == VALIDATE || state_q == ISSUE || state_q == RUN || state_q == STOPPING);
    // The real feeder exposes restart eligibility on ready even before valid.
    assign start_allowed = (state_q == IDLE) && m7_quiescent && !m7_fault_valid && !validate_pending &&
                           !(|irq_status) && (!REQUIRE_M7_READY_FOR_START || work_req_ready);
    assign validate_req = (state_q == VALIDATE) && !validate_sent_q;
    assign validate_cancel = (state_q == STOPPING) || ((state_q == VALIDATE) && (abort || m7_fault_valid || in_overflow || out_overflow || cycle_overflow));
    assign work_req_valid = (state_q == ISSUE);
    assign work_rsp_ready = (state_q == RUN && !success_pending_q) || state_q == STOPPING;
    assign cancel_req = (state_q == STOPPING);
    assign validation_bad = state_q == VALIDATE && validate_rsp && !validate_ok;
    assign response_fire = state_q == RUN && work_rsp_valid && work_rsp_ready;
    assign response_tag_bad = response_fire && (work_rsp_tag != active_tag);
    assign response_in_bad = (response_fire && (work_rsp_in_bytes != active_in || work_rsp_in_bytes != in_bytes_next)) ||
                             (state_q == RUN && success_pending_q && in_bytes_next != active_in);
    assign response_out_bad = (response_fire && (work_rsp_out_bytes != active_out || work_rsp_out_bytes != out_bytes_next)) ||
                              (state_q == RUN && success_pending_q && out_bytes_next != active_out);
    assign response_bad = response_tag_bad || response_in_bad || response_out_bad;
    assign unexpected_response = work_rsp_valid && (state_q == VALIDATE || state_q == ISSUE || (state_q == RUN && success_pending_q));
    assign observed_error = busy && (validation_bad || m7_fault_valid || in_overflow || out_overflow || cycle_overflow || response_bad || unexpected_response);
    always_comb begin
        fault_code = 0;
        fault_tag = active_tag;
        if (validation_bad) fault_code = validate_code;
        else if (unexpected_response) fault_code = ERR_UNEXPECTED_RSP;
        else if (response_tag_bad || (m7_fault_valid && m7_fault_tag != active_tag)) fault_code = ERR_RSP_TAG;
        else if (m7_fault_valid && m7_fault_code != ERR_M7_INPUT && m7_fault_code != ERR_M7_COMPUTE && m7_fault_code != ERR_M7_OUTPUT) fault_code = ERR_M7_UNKNOWN;
        else if (cycle_overflow) fault_code = ERR_CYCLE_OVERFLOW;
        else if (in_overflow) fault_code = ERR_IN_OVERFLOW;
        else if (response_in_bad) fault_code = ERR_RSP_IN;
        else if (m7_fault_valid && m7_fault_code == ERR_M7_INPUT) fault_code = ERR_M7_INPUT;
        else if (m7_fault_valid && m7_fault_code == ERR_M7_COMPUTE) fault_code = ERR_M7_COMPUTE;
        else if (out_overflow) fault_code = ERR_OUT_OVERFLOW;
        else if (response_out_bad) fault_code = ERR_RSP_OUT;
        else if (m7_fault_valid && m7_fault_code == ERR_M7_OUTPUT) fault_code = ERR_M7_OUTPUT;
        error_set = observed_error || ((state_q == STOPPING) && stop_error_q && m7_quiescent && !validate_pending);
        aborted_set = (state_q == STOPPING) && !stop_error_q && !observed_error && m7_quiescent && !validate_pending;
        done_set = (state_q == RUN) && !observed_error && !abort && m7_quiescent &&
                   (success_pending_q || (work_rsp_valid && work_rsp_ready && !response_bad));
    end
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= IDLE;
            validate_sent_q <= 0; stop_error_q <= 0; success_pending_q <= 0;
            active_tag <= 0; active_block <= 0; active_shape <= 0; active_work <= 0;
            active_in <= 0; active_out <= 0;
        end else begin
            case (state_q)
                IDLE: if (start) begin
                    active_tag <= host_tag; active_block <= block_id; active_shape <= shape_id;
                    active_work <= work_id; active_in <= expect_in_bytes; active_out <= expect_out_bytes;
                    validate_sent_q <= 0; stop_error_q <= 0; success_pending_q <= 0;
                    state_q <= VALIDATE;
                end
                VALIDATE: begin
                    if (validate_req) validate_sent_q <= 1;
                    if (observed_error) begin stop_error_q <= 1; state_q <= STOPPING; end
                    else if (abort) begin stop_error_q <= 0; state_q <= STOPPING; end
                    else if (validate_rsp) state_q <= ISSUE;
                end
                ISSUE: begin
                    if (observed_error) begin stop_error_q <= 1; state_q <= STOPPING; end
                    else if (abort) begin stop_error_q <= 0; state_q <= STOPPING; end
                    else if (work_req_valid && work_req_ready) state_q <= RUN;
                end
                RUN: begin
                    if (observed_error) begin stop_error_q <= 1; state_q <= STOPPING; end
                    else if (abort) begin stop_error_q <= 0; state_q <= STOPPING; end
                    else if (done_set) state_q <= TERMINAL;
                    else if (work_rsp_valid && work_rsp_ready) success_pending_q <= 1;
                end
                STOPPING: begin
                    if (observed_error) stop_error_q <= 1;
                    if (m7_quiescent && !validate_pending) state_q <= TERMINAL;
                end
                TERMINAL: if (!(|(irq_status & ~clear_mask))) state_q <= IDLE;
                default: state_q <= IDLE;
            endcase
        end
    end
endmodule
`default_nettype wire
