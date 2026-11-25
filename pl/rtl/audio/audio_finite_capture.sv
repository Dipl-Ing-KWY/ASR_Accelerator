`default_nettype none
// Test-only finite window around the existing M1 receiver, FIFO and packetizer.
module mic_finite_capture #(
    parameter integer SAMPLE_BITS=24, SLOT_EDGES=32, MSB_DELAY=1,
    parameter bit CHANNEL_LEVEL=1'b0,
    parameter integer PERIOD_SAMPLES=4096, FIFO_DEPTH=512, MAX_PERIODS=64
) (
    input wire logic clk_sample, clk_audio, rst_n, lrck, sd,
    input wire logic start_valid,
    input wire logic [63:0] start_epoch,
    input wire logic [31:0] start_periods,
    input wire logic abort, clock_error, m_axis_tready,
    output logic start_ready, reset_ready, busy, source_closed, drained, aborted,
    output logic fault_valid,
    output logic [7:0] fault_code,
    output logic [63:0] active_epoch, limit_samples,
    output logic snapshot_valid,
    output logic [63:0] source_count, fifo_push_count, drop_count, first_gap_index,
    output logic [31:0] source_crc32, fifo_high_water,
    output logic source_sample_toggle,
    output logic m_axis_tvalid,
    output logic [31:0] m_axis_tdata,
    output logic [3:0] m_axis_tkeep,
    output logic m_axis_tlast,
    output logic [63:0] axis_count,
    output logic [31:0] axis_packets, axis_crc32
);
    function automatic [31:0] crc_word(input [31:0] crc, input [31:0] data);
        reg [31:0] c;
        integer b;
        begin
            c = crc;
            for (b=0; b<32; b=b+1)
                c = (c >> 1) ^ ((c[0] ^ data[b]) ? 32'hedb88320 : 32'b0);
            crc_word = c;
        end
    endfunction
    function automatic [63:0] gray_to_bin(input [63:0] gray);
        integer k;
        begin
            gray_to_bin[63] = gray[63];
            for (k=62; k>=0; k=k-1) gray_to_bin[k] = gray_to_bin[k+1] ^ gray[k];
        end
    endfunction

    (* ASYNC_REG="TRUE" *) logic [7:0] sample_reset;
    (* ASYNC_REG="TRUE" *) logic [1:0] audio_reset;
    wire sample_rst_n = sample_reset[7];
    wire audio_rst_n = audio_reset[1];
    logic fifo_rst = 1'b1;
    logic sample_online;
    (* ASYNC_REG="TRUE" *) logic [1:0] sample_online_sync;
    always_ff @(posedge clk_sample or negedge rst_n)
        if (!rst_n) sample_reset <= '0;
        else sample_reset <= {sample_reset[6:0],1'b1};
    always_ff @(posedge clk_audio or negedge rst_n)
        if (!rst_n) audio_reset <= '0;
        else audio_reset <= {audio_reset[0],1'b1};
    always_ff @(posedge clk_sample) fifo_rst <= !sample_rst_n;
    always_ff @(posedge clk_sample or negedge rst_n)
        if (!rst_n) sample_online <= 1'b0;
        else sample_online <= sample_rst_n;

    logic started, request, stop_launch, wr_ready_launch;
    (* ASYNC_REG="TRUE" *) logic [1:0] req_sync, stop_sync, wr_ready_sync;
    (* ASYNC_REG="TRUE" *) logic [1:0] snap_sync, closed_sync;
    (* ASYNC_REG="TRUE" *) logic [7:0] src_fault_meta, src_fault_sync;
    logic src_ack, src_active, src_closed, src_snapshot;
    logic [63:0] src_limit;
    logic [7:0] src_fault;
    wire [63:0] rx_count, rx_drop, rx_gap, rx_index;
    wire rx_frame, rx_overflow, rx_saturated, rx_wr;
    wire signed [31:0] rx_pcm;
    wire fifo_full, wr_ready, rd_valid, rd_ready, rd_online;
    wire signed [31:0] rd_pcm;
    wire [63:0] rd_index;
    logic [63:0] push_count, pops, pop_gray;
    (* ASYNC_REG="TRUE" *) logic [63:0] pop_gray_meta, pop_gray_sync;
    logic [31:0] src_crc, high_water, axis_crc_state;
    logic [63:0] observed_rx_count;
    logic [63:0] snap_count, snap_push, snap_drop, snap_gap;
    logic [31:0] snap_crc, snap_water;
    logic [7:0] snap_fault;
    logic [7:0] snapshot_fault_audio;
    logic [63:0] expected_index;
    wire stopping = abort || clock_error || aborted || fault_valid;
    wire accept_fifo = src_active && !stop_sync[1] && !src_closed &&
                       !rx_frame && !rx_overflow && !rx_saturated;
    wire index_bad = rd_valid && rd_index != expected_index;
    wire admit = started && !stopping && !index_bad;
    wire fifo_pop = rd_valid && rd_ready;
    wire axis_fire = m_axis_tvalid && m_axis_tready;
    wire [7:0] fault_events = src_fault_sync |
        (clock_error ? 8'h02 : 8'h00) |
        ((started && index_bad && !stopping) ? 8'h10 : 8'h00) |
        ((axis_fire && axis_count >= limit_samples) ? 8'h20 : 8'h00) |
        ((started && source_closed && snapshot_valid && axis_count == limit_samples &&
          (axis_packets != limit_samples / PERIOD_SAMPLES || source_crc32 != axis_crc32)) ? 8'h20 : 8'h00) |
        ((start_valid && start_ready && (start_epoch == 0 || start_periods == 0 ||
          start_periods > MAX_PERIODS)) ? 8'h80 : 8'h00) |
        (snapshot_valid ? snapshot_fault_audio : 8'h00);
    wire [63:0] occupancy = push_count - gray_to_bin(pop_gray_sync);
    wire [63:0] next_occupancy = occupancy + (rx_wr && accept_fifo ? 64'd1 : 64'd0);

    i2s_rx #(.SAMPLE_BITS(SAMPLE_BITS),.SLOT_EDGES(SLOT_EDGES),.MSB_DELAY(MSB_DELAY),
             .INDEX_BITS(64),.CHANNEL_LEVEL(CHANNEL_LEVEL),.SAMPLE_FALLING(1'b0)) receiver (
        .bclk(clk_sample),.rst_n(sample_rst_n),.capture_enable(accept_fifo),.lrck(lrck),.sd(sd),
        .fifo_full(fifo_full),.fifo_wr_en(rx_wr),.fifo_pcm(rx_pcm),.fifo_index(rx_index),
        .source_count(rx_count),.drop_count(rx_drop),.first_gap_index(rx_gap),
        .framing_fault(rx_frame),.overflow_fault(rx_overflow),.counters_saturated(rx_saturated)
    );
    audio_cdc_fifo #(.INDEX_BITS(64),.DEPTH(FIFO_DEPTH),.USE_XPM(1'b1)) fifo_link (
        .wr_clk(clk_sample),.rd_clk(clk_audio),.rst(fifo_rst),.wr_en(rx_wr && accept_fifo),
        .wr_pcm(rx_pcm),.wr_index(rx_index),.wr_full(fifo_full),.wr_ready(wr_ready),
        .rd_ready(rd_ready),.rd_valid(rd_valid),.rd_pcm(rd_pcm),.rd_index(rd_index),
        .rd_ready_for_capture(rd_online)
    );
    pcm_packetizer #(.PERIOD_SAMPLES(PERIOD_SAMPLES)) packetizer (
        .clk(clk_audio),.rst_n(audio_rst_n),.admit(admit),.fifo_valid(rd_valid),
        .fifo_ready(rd_ready),.fifo_pcm(rd_pcm),.m_axis_tvalid(m_axis_tvalid),
        .m_axis_tready(m_axis_tready),.m_axis_tdata(m_axis_tdata),
        .m_axis_tkeep(m_axis_tkeep),.m_axis_tlast(m_axis_tlast)
    );

    always_ff @(posedge clk_sample or negedge sample_rst_n) begin
        if (!sample_rst_n) begin
            req_sync <= '0; stop_sync <= '0; pop_gray_meta <= '0; pop_gray_sync <= '0;
            wr_ready_launch <= 0;
            src_ack <= 0; src_active <= 0; src_closed <= 0; src_snapshot <= 0;
            src_limit <= 0; src_fault <= 0; push_count <= 0; src_crc <= 32'hffffffff;
            high_water <= 0; source_sample_toggle <= 0; observed_rx_count <= 0;
            snap_count <= 0; snap_push <= 0; snap_drop <= 0; snap_gap <= 0;
            snap_crc <= 0; snap_water <= 0; snap_fault <= 0;
        end else begin
            req_sync <= {req_sync[0], request};
            stop_sync <= {stop_sync[0], stop_launch};
            wr_ready_launch <= wr_ready;
            pop_gray_meta <= pop_gray; pop_gray_sync <= pop_gray_meta;
            if (req_sync[1] && !src_ack) begin
                src_limit <= limit_samples;
                src_active <= 1;
                src_ack <= 1;
            end
            if (rx_wr && accept_fifo) begin
                push_count <= push_count + 1'b1;
                src_crc <= crc_word(src_crc, rx_pcm);
                if (next_occupancy > high_water) high_water <= next_occupancy[31:0];
                if (rx_index == src_limit - 1'b1) begin
                    src_closed <= 1;
                    src_active <= 0;
                end
            end
            if (rx_count != observed_rx_count) begin
                observed_rx_count <= rx_count;
                source_sample_toggle <= ~source_sample_toggle;
            end
            if (rx_frame) src_fault[2] <= 1;
            if (rx_overflow) src_fault[3] <= 1;
            if (rx_saturated) src_fault[6] <= 1;
            if (src_ack && (stop_sync[1] || rx_frame || rx_overflow || rx_saturated)) begin
                src_active <= 0;
                src_closed <= 1;
            end
            // Capture one cycle after closure/fault so receiver counters and the
            // final CRC update are included; payload remains stable until reset.
            if (!src_snapshot && src_ack && (src_closed || stop_sync[1] || rx_frame || rx_overflow || rx_saturated)) begin
                snap_count <= rx_count; snap_push <= push_count; snap_drop <= rx_drop; snap_gap <= rx_gap;
                snap_crc <= src_crc ^ 32'hffffffff; snap_water <= high_water;
                snap_fault <= src_fault | {1'b0,rx_saturated,2'b00,rx_overflow,rx_frame,2'b00};
                src_snapshot <= 1;
            end
        end
    end

    always_comb begin
        reset_ready = audio_rst_n && rd_online && wr_ready_sync[1] && sample_online_sync[1];
        start_ready = reset_ready && !started && !abort && !aborted && !clock_error && !fault_valid;
        // busy is context ownership, not the CSR RUNNING witness. The adapter
        // must synchronize the first source_sample_toggle transition for that.
        busy = started && !drained && !aborted && !fault_valid;
    end
    always_ff @(posedge clk_audio or negedge audio_rst_n) begin
        if (!audio_rst_n) begin
            started <= 0; request <= 0; stop_launch <= 0; active_epoch <= 0; limit_samples <= 0;
            wr_ready_sync <= '0; sample_online_sync <= '0; snap_sync <= '0; closed_sync <= '0;
            src_fault_meta <= '0; src_fault_sync <= '0;
            source_closed <= 0; snapshot_valid <= 0; drained <= 0; aborted <= 0;
            fault_valid <= 0; fault_code <= 0;
            source_count <= 0; fifo_push_count <= 0; drop_count <= 0; first_gap_index <= 0;
            source_crc32 <= 0; fifo_high_water <= 0; snapshot_fault_audio <= 0;
            axis_count <= 0; axis_packets <= 0; axis_crc_state <= 32'hffffffff;
            expected_index <= 0; pops <= 0; pop_gray <= 0;
        end else begin
            wr_ready_sync <= {wr_ready_sync[0],wr_ready_launch};
            stop_launch <= stopping;
            sample_online_sync <= {sample_online_sync[0],sample_online};
            snap_sync <= {snap_sync[0],src_snapshot};
            closed_sync <= {closed_sync[0],src_closed};
            src_fault_meta <= src_fault; src_fault_sync <= src_fault_meta;
            if (start_valid && start_ready) begin
                started <= 1;
                if (start_epoch == 0 || start_periods == 0 || start_periods > MAX_PERIODS) begin
                    fault_valid <= 1;
                end else begin
                    active_epoch <= start_epoch;
                    limit_samples <= 64'(PERIOD_SAMPLES) * start_periods;
                    request <= 1;
                end
            end
            if (abort) aborted <= 1;
            if (fault_events != 0) begin
                fault_valid <= 1;
                fault_code <= fault_code | fault_events;
            end
            if (closed_sync[1]) source_closed <= 1;
            if (snap_sync[1] && !snapshot_valid) begin
                source_count <= snap_count; fifo_push_count <= snap_push; drop_count <= snap_drop;
                first_gap_index <= snap_gap; source_crc32 <= snap_crc; fifo_high_water <= snap_water;
                snapshot_fault_audio <= snap_fault;
                snapshot_valid <= 1;
            end
            if (fifo_pop) begin
                expected_index <= expected_index + 1'b1;
                pops <= pops + 1'b1;
                pop_gray <= ((pops + 1'b1) >> 1) ^ (pops + 1'b1);
            end
            if (axis_fire) begin
                axis_count <= axis_count + 1'b1;
                axis_crc_state <= crc_word(axis_crc_state, m_axis_tdata);
                if (m_axis_tlast) axis_packets <= axis_packets + 1'b1;
            end
            if (started && source_closed && snapshot_valid && !stopping && !index_bad &&
                axis_count == limit_samples && !m_axis_tvalid && !rd_valid &&
                source_count == limit_samples && fifo_push_count == limit_samples && drop_count == 0 &&
                axis_packets == limit_samples / PERIOD_SAMPLES && source_crc32 == axis_crc32)
                drained <= 1;
            if (abort || fault_valid || fault_events != 0) drained <= 0;
        end
    end
    assign axis_crc32 = axis_crc_state ^ 32'hffffffff;
`ifndef SYNTHESIS
    initial begin
        if (PERIOD_SAMPLES < 1 || MAX_PERIODS < 1)
            $fatal(1, "finite capture period parameters must be positive");
    end
`endif
endmodule
`default_nettype wire
