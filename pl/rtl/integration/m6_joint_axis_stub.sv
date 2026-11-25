`default_nettype none
// Synthetic P3-004 loopback peer: this is not a compute datapath.
module m6_joint_axis_stub (
    input wire logic clk_compute, rst_compute,
    input wire logic work_req_valid,
    output logic work_req_ready,
    input wire logic [31:0] work_req_tag, work_req_block_id, work_req_shape_id, work_req_work_id,
    input wire logic [31:0] work_req_expect_in_bytes, work_req_expect_out_bytes,
    output logic work_rsp_valid,
    input wire logic work_rsp_ready,
    output logic [31:0] work_rsp_tag, work_rsp_in_bytes, work_rsp_out_bytes,
    input wire logic cancel_req,
    output logic m7_fault_valid,
    output logic [31:0] m7_fault_tag, m7_fault_code,
    output logic m7_quiescent,
    output logic m7_in_fire,
    output logic [7:0] m7_in_keep,
    output logic m7_out_fire,
    output logic [7:0] m7_out_keep,
    input wire logic [63:0] s_axis_tdata,
    input wire logic [7:0] s_axis_tkeep,
    input wire logic s_axis_tvalid, s_axis_tlast,
    output logic s_axis_tready,
    output logic [63:0] m_axis_tdata,
    output logic [7:0] m_axis_tkeep,
    output logic m_axis_tvalid, m_axis_tlast,
    input wire logic m_axis_tready
);
    import m6_control_params_pkg::*;
    typedef enum logic [2:0] {IDLE, RECEIVE, SEND, RESPONSE, DROP, DROP_HELD} state_t;
    state_t state_q;
    logic [63:0] data_q [0:2];
    logic [1:0] input_index_q, output_index_q;
    logic [31:0] tag_q, expected_in_q, expected_out_q, in_count_q, out_count_q;
    logic [64:0] selected_row;
    logic [7:0] expected_keep;
    logic expected_last, malformed;
    logic [3:0] input_bytes, output_bytes;

    assign selected_row = lookup_work(work_req_block_id, work_req_shape_id, work_req_work_id);
    assign work_req_ready = (state_q == IDLE) && !cancel_req && !rst_compute;
    assign s_axis_tready = !rst_compute && (state_q == RECEIVE || state_q == DROP || state_q == DROP_HELD);
    assign m_axis_tvalid = !rst_compute && (state_q == SEND || state_q == DROP_HELD);
    assign m_axis_tdata = (output_index_q == 0) ? data_q[0] : {24'b0, data_q[1][39:0]};
    assign m_axis_tkeep = (output_index_q == 0) ? 8'hff : 8'h1f;
    assign m_axis_tlast = (expected_out_q <= 8) || (output_index_q != 0);
    assign m7_in_fire = s_axis_tvalid && s_axis_tready;
    assign m7_in_keep = s_axis_tkeep;
    assign m7_out_fire = m_axis_tvalid && m_axis_tready;
    assign m7_out_keep = m_axis_tkeep;
    assign m7_quiescent = (state_q == IDLE || state_q == DROP) && !rst_compute;
    assign work_rsp_valid = (state_q == RESPONSE) && !cancel_req && !rst_compute;
    assign work_rsp_tag = tag_q;
    assign work_rsp_in_bytes = in_count_q;
    assign work_rsp_out_bytes = out_count_q;
    assign expected_last = (in_count_q + 32'd8 >= expected_in_q);
    assign expected_keep = (expected_in_q - in_count_q >= 8) ? 8'hff : 8'h1f;
    assign malformed = (s_axis_tkeep != expected_keep) || (s_axis_tlast != expected_last);
    always_comb begin
        input_bytes = 0;
        output_bytes = 0;
        for (integer i = 0; i < 8; i = i + 1) begin
            input_bytes = input_bytes + s_axis_tkeep[i];
            output_bytes = output_bytes + m_axis_tkeep[i];
        end
    end
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= IDLE;
            data_q[0] <= 0; data_q[1] <= 0; data_q[2] <= 0;
            input_index_q <= 0; output_index_q <= 0;
            tag_q <= 0; expected_in_q <= 0; expected_out_q <= 0;
            in_count_q <= 0; out_count_q <= 0;
            m7_fault_valid <= 0; m7_fault_tag <= 0; m7_fault_code <= 0;
        end else begin
            case (state_q)
                IDLE: if (work_req_valid && work_req_ready) begin
                    tag_q <= work_req_tag;
                    expected_in_q <= work_req_expect_in_bytes;
                    expected_out_q <= work_req_expect_out_bytes;
                    in_count_q <= 0; out_count_q <= 0;
                    input_index_q <= 0; output_index_q <= 0;
                    if (!selected_row[64] || selected_row[63:32] != work_req_expect_in_bytes ||
                        selected_row[31:0] != work_req_expect_out_bytes) begin
                        m7_fault_valid <= 1;
                        m7_fault_tag <= work_req_tag;
                        m7_fault_code <= ERR_M7_INPUT;
                        state_q <= DROP;
                    end else state_q <= RECEIVE;
                end
                RECEIVE: begin
                    if (m7_in_fire) begin
                        in_count_q <= in_count_q + input_bytes;
                        if (malformed) begin
                            m7_fault_valid <= 1;
                            m7_fault_tag <= tag_q;
                            m7_fault_code <= ERR_M7_INPUT;
                            state_q <= DROP;
                        end else if (!cancel_req) begin
                            data_q[input_index_q] <= s_axis_tdata;
                            if (expected_last) begin
                                output_index_q <= 0;
                                state_q <= SEND;
                            end else input_index_q <= input_index_q + 1'b1;
                        end
                    end
                    if (cancel_req && !(m7_in_fire && malformed)) state_q <= DROP;
                end
                SEND: begin
                    if (m7_out_fire) out_count_q <= out_count_q + output_bytes;
                    if (cancel_req) begin
                        if (m7_out_fire) state_q <= DROP;
                        else state_q <= DROP_HELD;
                    end else if (m7_out_fire) begin
                        if (m_axis_tlast) state_q <= RESPONSE;
                        else output_index_q <= output_index_q + 1'b1;
                    end
                end
                DROP_HELD: if (m7_out_fire) begin
                    out_count_q <= out_count_q + output_bytes;
                    state_q <= DROP;
                end
                RESPONSE: begin
                    if (cancel_req) state_q <= DROP;
                    else if (work_rsp_ready) state_q <= IDLE;
                end
                DROP: ;
                default: state_q <= DROP;
            endcase
            if (cancel_req && state_q == IDLE) state_q <= DROP;
        end
    end
endmodule
`default_nettype wire
