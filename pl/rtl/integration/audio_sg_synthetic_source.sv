`default_nettype none
// Test-only fixed packet source; samples are synthetic and have no ADC timing.
module audio_sg_synthetic_source (
    input wire clk_audio,
    input wire rst_audio,
    input wire [31:0] probe_control,
    output wire [31:0] probe_status,
    output reg [31:0] m_axis_tdata,
    output wire [3:0] m_axis_tkeep,
    output reg m_axis_tlast,
    output reg m_axis_tvalid,
    input wire m_axis_tready
);
    import audio_sg_board_params_pkg::*;
    reg busy_q, done_q, fault_q, sticky_stop_q, accepted_go_q;
    reg [8:0] accepted_beats_q;
    reg [2:0] completed_packets_q, packet_count_q;
    reg [7:0] first_q, seed_q;
    reg [5:0] sample_q;
    wire reset_effective = rst_audio | (|(probe_control & CTRL_RESET));
    wire stop_req = |(probe_control & CTRL_STOP);
    wire go_value = |(probe_control & CTRL_GO);
    wire go_changed = go_value != accepted_go_q;
    wire [2:0] requested_packets = (probe_control & CTRL_PACKET_MASK) >> CTRL_PACKET_SHIFT;
    wire [7:0] requested_first = (probe_control & CTRL_FIRST_SEQUENCE_MASK) >> CTRL_FIRST_SEQUENCE_SHIFT;
    wire [7:0] requested_seed = (probe_control & CTRL_EPOCH_SEED_MASK) >> CTRL_EPOCH_SEED_SHIFT;
    wire request_valid = !(|(probe_control & CTRL_RESERVED_MASK)) && requested_packets >= 1 &&
        requested_packets <= SLOT_COUNT && requested_seed != 0 &&
        ({1'b0, requested_first} + {6'b0, requested_packets} <= 9'd256);
    wire fire = m_axis_tvalid && m_axis_tready;

    function automatic [31:0] sample_word(input [7:0] seed, input [7:0] seq, input [5:0] sample);
        reg [23:0] raw;
        begin
            raw = {seed, seq, 2'b00, sample} ^ (sample[0] ? 24'h800000 : 24'h000000);
            sample_word = {{8{raw[23]}}, raw};
        end
    endfunction

    assign m_axis_tkeep = 4'hf;
    assign probe_status = FIXTURE_ID |
        ({29'b0, completed_packets_q} << STATUS_PACKETS_SHIFT) |
        ({23'b0, accepted_beats_q} << STATUS_BEATS_SHIFT) |
        (accepted_go_q ? STATUS_ACCEPTED_GO : 32'b0) |
        (m_axis_tready ? STATUS_TREADY : 32'b0) |
        (m_axis_tvalid ? STATUS_TVALID : 32'b0) |
        (!busy_q ? STATUS_QUIESCENT : 32'b0) |
        (fault_q ? STATUS_FAULT : 32'b0) |
        (done_q ? STATUS_DONE : 32'b0) |
        (busy_q ? STATUS_BUSY : 32'b0) |
        (reset_effective ? STATUS_RESET : 32'b0);

    always @(posedge clk_audio) begin
        if (reset_effective) begin
            busy_q <= 0; done_q <= 0; fault_q <= 0; sticky_stop_q <= 0;
            accepted_go_q <= 0; accepted_beats_q <= 0; completed_packets_q <= 0;
            packet_count_q <= 0; first_q <= 0; seed_q <= 0; sample_q <= 0;
            m_axis_tdata <= 0; m_axis_tlast <= 0; m_axis_tvalid <= 0;
        end else if (stop_req || sticky_stop_q || fault_q || (go_changed && (busy_q || !request_valid))) begin
            if (stop_req) sticky_stop_q <= 1;
            if (!stop_req && !sticky_stop_q && !fault_q && go_changed && (busy_q || !request_valid)) fault_q <= 1;
            busy_q <= 0; done_q <= 0;
            if (fire) begin
                accepted_beats_q <= accepted_beats_q + 1'b1;
                if (m_axis_tlast) completed_packets_q <= completed_packets_q + 1'b1;
                m_axis_tvalid <= 0;
            end
        end else if (go_changed) begin
            accepted_go_q <= go_value;
            busy_q <= 1; done_q <= 0; accepted_beats_q <= 0; completed_packets_q <= 0;
            packet_count_q <= requested_packets; first_q <= requested_first; seed_q <= requested_seed; sample_q <= 0;
            m_axis_tdata <= sample_word(requested_seed, requested_first, 0);
            m_axis_tlast <= 0; m_axis_tvalid <= 1;
        end else if (fire && busy_q) begin
            accepted_beats_q <= accepted_beats_q + 1'b1;
            if (sample_q == PERIOD_SAMPLES - 1) begin
                completed_packets_q <= completed_packets_q + 1'b1;
                if (completed_packets_q + 1'b1 == packet_count_q) begin
                    busy_q <= 0; done_q <= 1; m_axis_tvalid <= 0;
                end else begin
                    sample_q <= 0;
                    m_axis_tdata <= sample_word(seed_q, first_q + completed_packets_q + 1'b1, 0);
                    m_axis_tlast <= 0;
                end
            end else begin
                sample_q <= sample_q + 1'b1;
                m_axis_tdata <= sample_word(seed_q, first_q + completed_packets_q, sample_q + 1'b1);
                m_axis_tlast <= (sample_q == PERIOD_SAMPLES - 2);
            end
        end
    end
endmodule
`default_nettype wire
