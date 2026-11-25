// clk_sample already has the verified I2S sampling polarity. The control
// adapter and AXIS consumer operate on clk_audio.
module audio_capture_top #(
    parameter integer SAMPLE_BITS = 0,
    parameter integer SLOT_EDGES = 0,
    parameter integer MSB_DELAY = 0,
    parameter bit CHANNEL_LEVEL = 1'b0,
    parameter integer INDEX_BITS = 64,
    parameter integer PERIOD_SAMPLES = 0,
    parameter integer FIFO_DEPTH = 16,
    parameter bit USE_XPM = 1'b1
) (
    input logic clk_sample, clk_audio, rst_n,
    input logic lrck, sd,
    input logic configure, start, stop, clear_fault, cancel,
    input logic profile_valid, dma_armed, dma_stopped, restart_ready,
    input logic external_clock_error,
    input logic [63:0] requested_epoch,
    output logic [2:0] state,
    output logic [63:0] active_epoch,
    output logic source_stopped, cleanup_done, fault_valid,
    output logic [3:0] first_fault,
    input logic snapshot_req_valid,
    input logic [63:0] snapshot_req_id,
    input logic snapshot_rsp_ready,
    output logic snapshot_req_ready, snapshot_rsp_valid,
    output logic [63:0] snapshot_rsp_id, snapshot_rsp_epoch,
    output logic [INDEX_BITS-1:0] snapshot_source_count, snapshot_drop_count,
    output logic [INDEX_BITS-1:0] snapshot_first_gap_index,
    output logic snapshot_saturated,
    output logic m_axis_tvalid,
    input logic m_axis_tready,
    output logic signed [31:0] m_axis_tdata,
    output logic [3:0] m_axis_tkeep,
    output logic m_axis_tlast
);
    (* ASYNC_REG = "TRUE" *) logic [1:0] ctl_reset_pipe;
    wire ctl_rst_n = ctl_reset_pipe[1];
    always_ff @(posedge clk_audio or negedge rst_n)
        if (!rst_n) ctl_reset_pipe <= '0;
        else ctl_reset_pipe <= {ctl_reset_pipe[0], 1'b1};

    logic capture_enable, packet_admit, reset_request;
    logic src_capture, source_epoch_valid, source_sample_seen;
    logic [63:0] source_epoch;
    logic command_enable, source_ack;
    logic fifo_src_rst = 1'b1;
    wire fifo_wr_en, fifo_full, fifo_domains_ready;
    wire signed [31:0] fifo_pcm, fifo_rd_pcm;
    wire [INDEX_BITS-1:0] fifo_index, source_count, drop_count, first_gap_index;
    wire overflow_fault, framing_fault, counters_saturated;
    wire rd_valid, rd_ready;
    (* ASYNC_REG = "TRUE" *) logic [1:0] cmd_at_src, ack_at_ctl;
    (* ASYNC_REG = "TRUE" *) logic [1:0] wr_reset_at_ctl, seen_at_ctl, epoch_at_ctl;
    (* ASYNC_REG = "TRUE" *) logic [2:0] fault_meta, fault_at_ctl;
    (* ASYNC_REG = "TRUE" *) logic [7:0] sample_reset_pipe;
    (* ASYNC_REG = "TRUE" *) logic [1:0] pcm_reset_pipe;
    typedef enum logic [1:0] {ASSERT_EPOCH_RESET, WAIT_FIFO_READY, READY, WAIT_REQUEST_LOW} reset_phase_t;
    reset_phase_t reset_phase;
    logic epoch_released;
    wire epoch_rst_n = epoch_released;
    wire sample_rst_n = sample_reset_pipe[7];
    wire pcm_rst_n = pcm_reset_pipe[1];
    wire command_idle = command_enable == ack_at_ctl[1];
    wire source_quiescent = reset_request ||
                            (cleanup_done && command_idle && !command_enable && !capture_enable);

    always_ff @(posedge clk_sample or negedge epoch_rst_n)
        if (!epoch_rst_n) sample_reset_pipe <= '0;
        else sample_reset_pipe <= {sample_reset_pipe[6:0], 1'b1};

    always_ff @(posedge clk_audio or negedge epoch_rst_n)
        if (!epoch_rst_n) pcm_reset_pipe <= '0;
        else pcm_reset_pipe <= {pcm_reset_pipe[0], 1'b1};

    // XPM reset is synchronous to its write clock. The release pipeline
    // holds it high for at least eight sample edges after epoch reset releases.
    always_ff @(posedge clk_sample) fifo_src_rst <= !sample_rst_n;
    always_ff @(posedge clk_audio or negedge ctl_rst_n)
        if (!ctl_rst_n) wr_reset_at_ctl <= '0;
        else wr_reset_at_ctl <= {wr_reset_at_ctl[0], fifo_src_rst};

    assign cleanup_done = reset_phase == READY || reset_phase == WAIT_REQUEST_LOW;
    always_ff @(posedge clk_audio or negedge ctl_rst_n) begin
        if (!ctl_rst_n) begin
            reset_phase <= ASSERT_EPOCH_RESET;
            epoch_released <= 1'b0;
        end
        else case (reset_phase)
            ASSERT_EPOCH_RESET: if (wr_reset_at_ctl[1]) begin
                epoch_released <= 1'b1;
                reset_phase <= WAIT_FIFO_READY;
            end
            WAIT_FIFO_READY: if (fifo_domains_ready && pcm_rst_n)
                reset_phase <= WAIT_REQUEST_LOW;
            WAIT_REQUEST_LOW: if (!reset_request) reset_phase <= READY;
            READY: if (reset_request) begin
                epoch_released <= 1'b0;
                reset_phase <= ASSERT_EPOCH_RESET;
            end
            default: begin
                epoch_released <= 1'b0;
                reset_phase <= ASSERT_EPOCH_RESET;
            end
        endcase
    end

    // One command outstanding. A cancel during an in-flight enable sends a
    // separate disable after the first acknowledgement. Quiescence waits for it.
    always_ff @(posedge clk_audio or negedge pcm_rst_n) begin
        if (!pcm_rst_n) begin
            ack_at_ctl <= '0;
            seen_at_ctl <= '0;
            epoch_at_ctl <= '0;
            fault_meta <= '0;
            fault_at_ctl <= '0;
            command_enable <= 1'b0;
        end else begin
            ack_at_ctl <= {ack_at_ctl[0], source_ack};
            seen_at_ctl <= {seen_at_ctl[0], source_sample_seen};
            epoch_at_ctl <= {epoch_at_ctl[0], source_epoch_valid};
            fault_meta <= {counters_saturated, framing_fault, overflow_fault};
            fault_at_ctl <= fault_meta;
            if (cleanup_done && command_idle && command_enable != capture_enable)
                command_enable <= capture_enable;
        end
    end

    // active_epoch is latched by CONFIG before start, and held until this
    // capture has stopped and both sides have completed cleanup.
    always_ff @(posedge clk_sample or negedge sample_rst_n) begin
        if (!sample_rst_n) begin
            cmd_at_src <= '0;
            source_ack <= 1'b0;
            src_capture <= 1'b0;
            source_epoch_valid <= 1'b0;
            source_sample_seen <= 1'b0;
            source_epoch <= '0;
        end else begin
            cmd_at_src <= {cmd_at_src[0], command_enable};
            if (cmd_at_src[1] != source_ack) begin
                src_capture <= cmd_at_src[1];
                source_ack <= cmd_at_src[1];
                if (cmd_at_src[1]) begin
                    source_epoch <= active_epoch;
                    source_epoch_valid <= 1'b1;
                end
            end
            if (fifo_wr_en && !fifo_full) source_sample_seen <= 1'b1;
        end
    end

    capture_lifecycle lifecycle (
        .clk(clk_audio), .rst_n(ctl_rst_n), .configure(configure), .start(start), .stop(stop),
        .clear_fault(clear_fault), .cancel(cancel), .profile_valid(profile_valid),
        .dma_armed(dma_armed), .dma_stopped(dma_stopped), .fifo_domains_ready(fifo_domains_ready),
        .cleanup_done(cleanup_done), .restart_ready(restart_ready), .requested_epoch(requested_epoch),
        .source_running(seen_at_ctl[1]), .source_quiescent(source_quiescent),
        .fault_in({external_clock_error, fault_at_ctl}), .state(state), .active_epoch(active_epoch),
        .capture_enable(capture_enable), .packet_admit(packet_admit), .reset_request(reset_request),
        .source_stopped(source_stopped), .fault_valid(fault_valid), .first_fault(first_fault)
    );

    i2s_rx #(.SAMPLE_BITS(SAMPLE_BITS), .SLOT_EDGES(SLOT_EDGES), .MSB_DELAY(MSB_DELAY),
             .INDEX_BITS(INDEX_BITS), .CHANNEL_LEVEL(CHANNEL_LEVEL), .SAMPLE_FALLING(1'b0)) receiver (
        .bclk(clk_sample), .rst_n(sample_rst_n), .capture_enable(src_capture), .lrck(lrck), .sd(sd),
        .fifo_full(fifo_full), .fifo_wr_en(fifo_wr_en), .fifo_pcm(fifo_pcm), .fifo_index(fifo_index),
        .source_count(source_count), .drop_count(drop_count), .first_gap_index(first_gap_index),
        .framing_fault(framing_fault), .overflow_fault(overflow_fault), .counters_saturated(counters_saturated)
    );

    audio_cdc_fifo #(.INDEX_BITS(INDEX_BITS), .DEPTH(FIFO_DEPTH), .USE_XPM(USE_XPM)) fifo_link (
        .wr_clk(clk_sample), .rd_clk(clk_audio), .rst(fifo_src_rst), .wr_en(fifo_wr_en),
        .wr_pcm(fifo_pcm), .wr_index(fifo_index), .wr_full(fifo_full), .wr_ready(),
        .rd_ready(rd_ready), .rd_valid(rd_valid), .rd_pcm(fifo_rd_pcm), .rd_index(),
        .rd_ready_for_capture(fifo_domains_ready)
    );

    pcm_packetizer #(.PERIOD_SAMPLES(PERIOD_SAMPLES)) packetizer (
        .clk(clk_audio), .rst_n(pcm_rst_n), .admit(packet_admit),
        .fifo_valid(rd_valid), .fifo_pcm(fifo_rd_pcm), .fifo_ready(rd_ready),
        .m_axis_tvalid(m_axis_tvalid), .m_axis_tready(m_axis_tready),
        .m_axis_tdata(m_axis_tdata), .m_axis_tkeep(m_axis_tkeep), .m_axis_tlast(m_axis_tlast)
    );

    wire snapshot_idle;
    assign snapshot_req_ready = epoch_at_ctl[1] && snapshot_idle;
    capture_status_snapshot #(.INDEX_BITS(INDEX_BITS)) status_snapshot (
        .src_clk(clk_sample), .src_rst_n(sample_rst_n), .ctl_clk(clk_audio), .ctl_rst_n(pcm_rst_n),
        .source_count(source_count), .drop_count(drop_count), .first_gap_index(first_gap_index),
        .saturated(counters_saturated), .epoch(source_epoch),
        .req_valid(snapshot_req_valid && epoch_at_ctl[1]), .req_id(snapshot_req_id),
        .rsp_ready(snapshot_rsp_ready), .cancel(cancel), .req_ready(snapshot_idle),
        .rsp_valid(snapshot_rsp_valid), .rsp_id(snapshot_rsp_id), .rsp_epoch(snapshot_rsp_epoch),
        .rsp_source_count(snapshot_source_count), .rsp_drop_count(snapshot_drop_count),
        .rsp_first_gap_index(snapshot_first_gap_index), .rsp_saturated(snapshot_saturated)
    );
endmodule
