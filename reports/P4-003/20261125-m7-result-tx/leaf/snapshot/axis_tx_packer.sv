`default_nettype none

module axis_tx_packer (
    input  logic        clk_compute,
    input  logic        rst_compute,
    input  logic        cancel,
    input  logic        start_valid,
    output logic        start_ready,
    input  logic [6:0]  start_words,
    output logic        rd_en,
    output logic [4:0]  rd_pair_addr,
    input  logic        rd_valid,
    input  logic [63:0] rd_data,
    output logic        m_axis_tvalid,
    input  logic        m_axis_tready,
    output logic [63:0] m_axis_tdata,
    output logic [7:0]  m_axis_tkeep,
    output logic        m_axis_tlast,
    output logic [8:0]  tx_bytes,
    output logic        tx_done,
    output logic        fault,
    output logic        quiescent
);

    typedef enum logic [1:0] {ST_IDLE, ST_ACTIVE, ST_STOPPED} state_t;
    state_t state_q;

    logic [6:0] words_q;
    logic [5:0] pair_index_q;
    logic read_pending_q;
    logic fault_q;
    logic beat_fire;
    logic final_beat;
    logic response_needed;

    always_comb begin
        start_ready = (state_q == ST_IDLE) && !cancel;
        rd_en = (state_q == ST_ACTIVE) && !cancel && !read_pending_q &&
                !m_axis_tvalid;
        rd_pair_addr = pair_index_q[4:0];
        beat_fire = m_axis_tvalid && m_axis_tready;
        final_beat = (pair_index_q == ((words_q - 1'b1) >> 1));
        response_needed = read_pending_q;
        quiescent = ((state_q == ST_IDLE) || (state_q == ST_STOPPED)) &&
                    !m_axis_tvalid && !response_needed;
    end

    assign fault = fault_q;

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= ST_IDLE;
            words_q <= '0;
            pair_index_q <= '0;
            read_pending_q <= 1'b0;
            fault_q <= 1'b0;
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
                    if (!(words_q[0] && final_beat))
                        m_axis_tdata[63:32] <= rd_data[63:32];
                    else
                        m_axis_tdata[63:32] <= 32'b0;
                    m_axis_tkeep <= (words_q[0] && final_beat) ? 8'h0f : 8'hff;
                    m_axis_tlast <= final_beat;
                end
            end else if (rd_valid) begin
                // Unsolicited responses are ignored; only a tracked request owns data.
            end

            if (cancel) begin
                if (m_axis_tvalid) begin
                    // A promised beat remains stable until the receiver accepts it.
                    if (beat_fire) begin
                        tx_bytes <= tx_bytes + ((m_axis_tkeep == 8'h0f) ? 9'd4 : 9'd8);
                        m_axis_tvalid <= 1'b0;
                        m_axis_tdata <= '0;
                        m_axis_tkeep <= '0;
                        m_axis_tlast <= 1'b0;
                    end
                end
                if (!m_axis_tvalid && !read_pending_q)
                    state_q <= ST_STOPPED;
                else
                    state_q <= ST_STOPPED;
            end else if (state_q == ST_IDLE) begin
                if (start_valid && start_ready) begin
                    if ((start_words == 0) || (start_words > 64)) begin
                        fault_q <= 1'b1;
                        state_q <= ST_STOPPED;
                    end else begin
                        words_q <= start_words;
                        pair_index_q <= '0;
                        tx_bytes <= '0;
                        state_q <= ST_ACTIVE;
                    end
                end
            end else if (state_q == ST_ACTIVE) begin
                if (beat_fire) begin
                    tx_bytes <= tx_bytes + ((m_axis_tkeep == 8'h0f) ? 9'd4 : 9'd8);
                    m_axis_tvalid <= 1'b0;
                    m_axis_tdata <= '0;
                    m_axis_tkeep <= '0;
                    m_axis_tlast <= 1'b0;
                    if (final_beat) begin
                        tx_done <= 1'b1;
                        state_q <= ST_IDLE;
                    end else begin
                        pair_index_q <= pair_index_q + 1'b1;
                    end
                end
            end else if (state_q == ST_STOPPED) begin
                if (beat_fire) begin
                    tx_bytes <= tx_bytes + ((m_axis_tkeep == 8'h0f) ? 9'd4 : 9'd8);
                    m_axis_tvalid <= 1'b0;
                    m_axis_tdata <= '0;
                    m_axis_tkeep <= '0;
                    m_axis_tlast <= 1'b0;
                end
            end
        end
    end

endmodule

`default_nettype wire
