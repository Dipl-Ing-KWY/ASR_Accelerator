// One pending PCM sample and a period counter controlled by AXIS handshakes.
module pcm_packetizer #(
    parameter integer PERIOD_SAMPLES = 0
) (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               admit,

    input  logic               fifo_valid,
    output logic               fifo_ready,
    input  logic signed [31:0] fifo_pcm,

    output logic               m_axis_tvalid,
    input  logic               m_axis_tready,
    output logic signed [31:0] m_axis_tdata,
    output logic [3:0]         m_axis_tkeep,
    output logic               m_axis_tlast
);

    localparam integer COUNT_BITS =
        (PERIOD_SAMPLES < 2) ? 1 : $clog2(PERIOD_SAMPLES);

    logic pending_valid;
    logic reset_qualified;
    logic signed [31:0] pending_sample;
    logic [COUNT_BITS-1:0] samples_sent;

    // The pending register deliberately does not use same-cycle fall-through.
    // Admission is independent of AXIS ready so a stalled beat remains stable.
    always_comb begin
        fifo_ready = rst_n && reset_qualified && admit && !pending_valid;
        m_axis_tvalid = pending_valid;
        m_axis_tdata = pending_sample;
        m_axis_tkeep = 4'b1111;
        m_axis_tlast = pending_valid &&
                       (samples_sent == PERIOD_SAMPLES - 1);
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pending_valid <= 1'b0;
            reset_qualified <= 1'b0;
            pending_sample <= 32'sd0;
            samples_sent <= '0;
        end else begin
            if (!reset_qualified) begin
                // The first active clock after local reset release is idle.
                reset_qualified <= 1'b1;
            end else begin
                if (fifo_valid && fifo_ready) begin
                    pending_sample <= fifo_pcm;
                    pending_valid <= 1'b1;
                end

                if (m_axis_tvalid && m_axis_tready) begin
                    pending_valid <= 1'b0;
                    if (m_axis_tlast) begin
                        samples_sent <= '0;
                    end else begin
                        samples_sent <= samples_sent + 1'b1;
                    end
                end
            end
        end
    end

`ifndef SYNTHESIS
    initial begin
        if (PERIOD_SAMPLES < 1) begin
            $fatal(1, "pcm_packetizer PERIOD_SAMPLES must be positive");
        end
    end
`endif

endmodule
