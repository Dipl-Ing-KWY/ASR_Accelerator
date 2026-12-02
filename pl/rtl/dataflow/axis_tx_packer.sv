`default_nettype none

module axis_tx_packer (
    input  wire logic        clk_compute,
    input  wire logic        rst_compute,
    input  wire logic        cancel,
    input  wire logic        start_valid,
    output logic        start_ready,
    input  wire logic [$clog2(p1006_reference_constants::TILE_M*p1006_reference_constants::TILE_N+1)-1:0] start_words,
    output logic        rd_en,
    output logic [$clog2((p1006_reference_constants::TILE_M*p1006_reference_constants::TILE_N+1)/2)-1:0] rd_pair_addr,
    input  wire logic        rd_valid,
    input  wire logic [63:0] rd_data,
    output logic        m_axis_tvalid,
    input  wire logic        m_axis_tready,
    output logic [63:0] m_axis_tdata,
    output logic [7:0]  m_axis_tkeep,
    output logic        m_axis_tlast,
    output logic [$clog2(p1006_reference_constants::TILE_M*p1006_reference_constants::TILE_N*4+1)-1:0] tx_bytes,
    output logic        tx_done,
    output logic        fault,
    output logic        quiescent
);

    typedef enum logic [1:0] {ST_IDLE, ST_ACTIVE, ST_STOPPED} state_t;
    typedef struct packed {
        logic [63:0] data;
        logic [7:0] keep;
        logic last;
    } axis_beat_t;

    import p1006_reference_constants::*;
    localparam integer COUNT_W = $clog2(TILE_M*TILE_N+1);
    localparam integer PAIR_W = $clog2((TILE_M*TILE_N+1)/2);
    localparam integer BYTE_W = $clog2(TILE_M*TILE_N*4+1);

    state_t state_q;
    axis_beat_t head_q, tail_q, response_beat;
    logic [1:0] buffered_q, occupied;
    logic [COUNT_W-1:0] words_q;
    logic [PAIR_W-1:0] issue_pair_q;
    logic issue_complete_q, read_pending_q, read_last_q, read_short_q;
    logic last_read, beat_fire, push;

    assign start_ready = state_q == ST_IDLE && !rst_compute && !cancel;
    assign quiescent = (state_q == ST_IDLE || state_q == ST_STOPPED) &&
                       buffered_q == 0 && !read_pending_q;

    assign m_axis_tvalid = buffered_q != 0;
    assign m_axis_tdata = head_q.data;
    assign m_axis_tkeep = head_q.keep;
    assign m_axis_tlast = head_q.last;
    assign beat_fire = m_axis_tvalid && m_axis_tready;

    // Reserve capacity for both queued beats and the outstanding synchronous
    // RAM response. A simultaneous handshake releases one credit.
    assign occupied = buffered_q + {1'b0, read_pending_q};
    assign rd_en = state_q == ST_ACTIVE && !rst_compute && !cancel &&
                   !issue_complete_q && (!read_pending_q || rd_valid) &&
                   ((occupied < 2) || beat_fire);
    assign rd_pair_addr = issue_pair_q;
    assign last_read = COUNT_W'(issue_pair_q) == ((words_q - 1'b1) >> 1);
    assign push = rd_valid && read_pending_q && state_q == ST_ACTIVE && !cancel;
    assign response_beat = {
        read_short_q ? {32'b0, rd_data[31:0]} : rd_data,
        read_short_q ? 8'h0f : 8'hff,
        read_last_q
    };

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= ST_IDLE;
            words_q <= '0;
            issue_pair_q <= '0;
            issue_complete_q <= 1'b0;
            read_pending_q <= 1'b0;
            read_last_q <= 1'b0;
            read_short_q <= 1'b0;
            buffered_q <= '0;
            head_q <= '0;
            tail_q <= '0;
            fault <= 1'b0;
            tx_bytes <= '0;
            tx_done <= 1'b0;
        end else begin
            tx_done <= 1'b0;
            read_pending_q <= rd_en || (read_pending_q && !rd_valid);
            if (rd_en) begin
                read_last_q <= last_read;
                read_short_q <= last_read && words_q[0];
                if (last_read) issue_complete_q <= 1'b1;
                else issue_pair_q <= issue_pair_q + 1'b1;
            end
            if (beat_fire)
                tx_bytes <= tx_bytes + ((head_q.keep == 8'h0f) ? BYTE_W'(4) : BYTE_W'(8));

            if (cancel || state_q == ST_STOPPED) begin
                // Only the head has been presented to AXIS. Retain it until
                // handshake; discard unpresented data and drain RAM responses.
                state_q <= ST_STOPPED;
                buffered_q <= (m_axis_tvalid && !beat_fire) ? 2'd1 : 2'd0;
            end else if (start_valid && start_ready) begin
                if (start_words == 0 || start_words > TILE_M*TILE_N) begin
                    fault <= 1'b1;
                    state_q <= ST_STOPPED;
                end else begin
                    words_q <= start_words;
                    issue_pair_q <= '0;
                    issue_complete_q <= 1'b0;
                    tx_bytes <= '0;
                    state_q <= ST_ACTIVE;
                end
            end else begin
                case ({push, beat_fire})
                    2'b10: buffered_q <= buffered_q + 1'b1;
                    2'b01: buffered_q <= buffered_q - 1'b1;
                    default: ;
                endcase
                // With two queued beats there is no outstanding response.
                if (beat_fire && buffered_q == 2) head_q <= tail_q;
                else if (push && (buffered_q == 0 || beat_fire)) head_q <= response_beat;
                if (push && buffered_q == 1 && !beat_fire) tail_q <= response_beat;

                if (state_q == ST_ACTIVE && beat_fire && head_q.last) begin
                    tx_done <= 1'b1;
                    state_q <= ST_IDLE;
                end
            end
        end
    end
endmodule
`default_nettype wire
