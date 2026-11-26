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
    state_t state_q;

    import p1006_reference_constants::*;
    localparam integer COUNT_W = $clog2(TILE_M*TILE_N+1);
    localparam integer PAIR_W = $clog2((TILE_M*TILE_N+1)/2);
    localparam integer BYTE_W = $clog2(TILE_M*TILE_N*4+1);
    logic [COUNT_W-1:0] words_q;
    logic [PAIR_W-1:0] pair_index_q;
    logic read_pending_q;
    logic beat_fire;
    logic final_beat;
    logic short_beat;

    assign start_ready = state_q == ST_IDLE && !rst_compute && !cancel;
    assign rd_en = state_q == ST_ACTIVE && !rst_compute && !cancel &&
                   !read_pending_q && !m_axis_tvalid;
    assign rd_pair_addr = pair_index_q;
    assign beat_fire = m_axis_tvalid && m_axis_tready;
    assign final_beat = pair_index_q == ((words_q - 1'b1) >> 1);
    assign short_beat = final_beat && words_q[0];
    assign quiescent = (state_q == ST_IDLE || state_q == ST_STOPPED) &&
                       !m_axis_tvalid && !read_pending_q;

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= ST_IDLE;
            words_q <= '0;
            pair_index_q <= '0;
            read_pending_q <= 1'b0;
            fault <= 1'b0;
            m_axis_tvalid <= 1'b0;
            m_axis_tdata <= '0;
            m_axis_tkeep <= '0;
            m_axis_tlast <= 1'b0;
            tx_bytes <= '0;
            tx_done <= 1'b0;
        end else begin
            tx_done <= 1'b0;

            if (rd_en)
                read_pending_q <= 1'b1;

            if (rd_valid && read_pending_q) begin
                read_pending_q <= 1'b0;
                if (!cancel && (state_q == ST_ACTIVE)) begin
                    m_axis_tvalid <= 1'b1;
                    m_axis_tdata[31:0] <= rd_data[31:0];
                    m_axis_tdata[63:32] <= short_beat ? 32'b0 : rd_data[63:32];
                    m_axis_tkeep <= short_beat ? 8'h0f : 8'hff;
                    m_axis_tlast <= final_beat;
                end
            end

            // An already presented beat retires on fire even in the stopped state.
            if (beat_fire) begin
                tx_bytes <= tx_bytes + ((m_axis_tkeep == 8'h0f) ? BYTE_W'(4) : BYTE_W'(8));
                m_axis_tvalid <= 1'b0;
                m_axis_tdata <= '0;
                m_axis_tkeep <= '0;
                m_axis_tlast <= 1'b0;
            end

            if (cancel) begin
                state_q <= ST_STOPPED;
            end else if (start_valid && start_ready) begin
                if (start_words == 0 || start_words > TILE_M*TILE_N) begin
                    fault <= 1'b1;
                    state_q <= ST_STOPPED;
                end else begin
                    words_q <= start_words;
                    pair_index_q <= '0;
                    tx_bytes <= '0;
                    state_q <= ST_ACTIVE;
                end
            end else if (state_q == ST_ACTIVE && beat_fire) begin
                if (final_beat) begin
                    tx_done <= 1'b1;
                    state_q <= ST_IDLE;
                end else begin
                    pair_index_q <= pair_index_q + 1'b1;
                end
            end
        end
    end

endmodule

`default_nettype wire
