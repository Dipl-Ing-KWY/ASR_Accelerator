`default_nettype none

// Test-only real ES8388 ADC adapter for the independent Audio SG path.
// GPIO mode bits select a finite 4096-sample period count: 00=64, 01=2,
// 10=224, 11=invalid. GO is a rising-edge command; RESET is active high.
module navigator_audio_mic_source #(
    parameter logic [31:0] FIXTURE_ID = 32'h4d49434d,
    parameter integer PERIOD_SAMPLES = 4096,
    parameter integer MAX_PERIODS = 224,
    parameter integer FIFO_DEPTH = 512,
    parameter bit ENABLE_PLAYBACK = 0
) (
    input  wire logic clk_sample,
    input  wire logic clk_audio,
    input  wire logic rst_audio,
    input  wire logic mclk_locked,
    input  wire logic [31:0] gpio_control,
    output logic [31:0] gpio_status,
    input  wire logic aud_lrc,
    input  wire logic aud_adcdat,
    inout  wire aud_scl,
    inout  wire aud_sda,
    output logic [31:0] m_axis_tdata,
    output logic [3:0] m_axis_tkeep,
    output logic m_axis_tlast,
    output logic m_axis_tvalid,
    input  wire logic m_axis_tready,
    input  wire logic dac_play,
    output wire logic codec_busy, codec_fault, dac_unmuted
);
    logic init_start_consumed;
    logic init_start_valid;
    logic scl_drive_low, sda_drive_low;
    logic init_ready, init_busy, init_done, init_fault, init_stop_completed;
    logic [3:0] init_fault_code;
    logic [5:0] init_ack_count;
    logic [4:0] init_write_count, init_write_index;
    logic [1:0] init_byte_index;
    logic [31:0] init_last_write;
    logic [2:0] init_phase;
    logic cap_rst_n;

    logic go_previous;
    logic start_pending;
    logic start_valid;
    logic start_ready;
    logic [31:0] selected_periods;
    logic adapter_fault;
    logic reset_ready, busy, source_closed, drained, aborted;
    logic fault_valid, snapshot_valid;
    logic [7:0] fault_code;
    logic [63:0] active_epoch, limit_samples;
    logic [63:0] source_count, fifo_push_count, drop_count, first_gap_index;
    logic [31:0] source_crc32, fifo_high_water;
    logic source_sample_toggle;
    logic [63:0] axis_count;
    logic [31:0] axis_packets, axis_crc32;

    localparam logic [31:0] CONTROL_RESET = 32'h00000001;
    localparam logic [31:0] CONTROL_GO = 32'h00000002;
    localparam logic [31:0] CONTROL_ABORT = 32'h00000004;
    localparam logic [31:0] CONTROL_MODE_MASK = 32'h00000018;

    assign aud_scl = scl_drive_low ? 1'b0 : 1'bz;
    assign aud_sda = sda_drive_low ? 1'b0 : 1'bz;
    assign codec_busy = init_busy;
    assign codec_fault = init_fault;
    assign cap_rst_n = !rst_audio && !(|(gpio_control & CONTROL_RESET));
    assign init_start_valid = mclk_locked && !rst_audio && !init_start_consumed &&
                              !init_done && !init_fault;

    always_ff @(posedge clk_audio or posedge rst_audio) begin
        if (rst_audio) begin
            init_start_consumed <= 1'b0;
        end else if (init_start_valid && init_start_ready) begin
            init_start_consumed <= 1'b1;
        end
    end

    logic init_start_ready;
    es8388_capture_init #(
        .QUARTER_CYCLES(500),
        .SETTLE_CYCLES(10000000),
        .BUS_FREE_TIMEOUT_CYCLES(5000000),
        .SCL_HIGH_TIMEOUT_CYCLES(50000),
        .STOP_TIMEOUT_CYCLES(50000),
        .TOTAL_TIMEOUT_CYCLES(100000000), .ENABLE_PLAYBACK(ENABLE_PLAYBACK)
    ) codec_init (
        .clk(clk_audio), .rst_n(!rst_audio), .start_valid(init_start_valid),
        .scl_in(aud_scl), .sda_in(aud_sda), .start_ready(init_start_ready),
        .scl_drive_low(scl_drive_low), .sda_drive_low(sda_drive_low),
        .busy(init_busy), .done(init_done), .ready(init_ready),
        .fault(init_fault), .stop_completed(init_stop_completed),
        .fault_code(init_fault_code), .ack_count(init_ack_count),
        .write_count(init_write_count), .write_index(init_write_index),
        .byte_index(init_byte_index), .last_write(init_last_write), .phase(init_phase), .dac_play(dac_play), .dac_unmuted(dac_unmuted)
    );

    always_ff @(posedge clk_audio or posedge rst_audio) begin
        if (rst_audio) begin
            go_previous <= 1'b0;
            start_pending <= 1'b0;
            selected_periods <= 32'd64;
            adapter_fault <= 1'b0;
        end else begin
            go_previous <= gpio_control[1];
            if (gpio_control[31:5] != 0) adapter_fault <= 1'b1;
            if (gpio_control[1] && !go_previous) begin
                case (gpio_control[4:3])
                    2'b00: selected_periods <= 32'd64;
                    2'b01: selected_periods <= 32'd2;
                    2'b10: selected_periods <= 32'd224;
                    default: adapter_fault <= 1'b1;
                endcase
                if (!init_ready || !start_ready || busy || start_pending)
                    adapter_fault <= 1'b1;
                else start_pending <= 1'b1;
            end
            if (start_valid && start_ready) start_pending <= 1'b0;
            if (gpio_control[0]) begin
                adapter_fault <= 1'b0;
                start_pending <= 1'b0;
            end
        end
    end

    assign start_valid = start_pending && init_ready && reset_ready && !adapter_fault;

    mic_finite_capture #(
        .SAMPLE_BITS(24), .SLOT_EDGES(32), .MSB_DELAY(1), .CHANNEL_LEVEL(1'b0),
        .PERIOD_SAMPLES(PERIOD_SAMPLES), .FIFO_DEPTH(FIFO_DEPTH),
        .MAX_PERIODS(MAX_PERIODS)
    ) capture (
        .clk_sample(clk_sample), .clk_audio(clk_audio), .rst_n(cap_rst_n),
        .lrck(aud_lrc), .sd(aud_adcdat),
        .start_valid(start_valid), .start_epoch(64'h00004d4943460001),
        .start_periods(selected_periods), .abort(gpio_control[2]), .clock_error(1'b0),
        .reset_ready(reset_ready), .start_ready(start_ready), .busy(busy),
        .source_closed(source_closed), .drained(drained), .aborted(aborted),
        .fault_valid(fault_valid), .fault_code(fault_code), .active_epoch(active_epoch),
        .limit_samples(limit_samples), .snapshot_valid(snapshot_valid),
        .source_count(source_count), .fifo_push_count(fifo_push_count),
        .drop_count(drop_count), .first_gap_index(first_gap_index),
        .source_crc32(source_crc32), .fifo_high_water(fifo_high_water),
        .source_sample_toggle(source_sample_toggle),
        .m_axis_tvalid(m_axis_tvalid), .m_axis_tready(m_axis_tready),
        .m_axis_tdata(m_axis_tdata), .m_axis_tkeep(m_axis_tkeep),
        .m_axis_tlast(m_axis_tlast), .axis_count(axis_count),
        .axis_packets(axis_packets), .axis_crc32(axis_crc32)
    );

    always_comb begin
        gpio_status = FIXTURE_ID & 32'hff000000;
        gpio_status[0] = init_ready;
        gpio_status[1] = reset_ready && !busy;
        gpio_status[2] = busy;
        gpio_status[3] = source_closed;
        gpio_status[4] = drained;
        gpio_status[5] = init_fault || fault_valid || adapter_fault;
        gpio_status[6] = m_axis_tvalid;
        gpio_status[7] = m_axis_tready;
        gpio_status[8] = (active_epoch == 64'h00004d4943460001) &&
                         (busy || source_closed || drained || fault_valid);
    end
endmodule

`default_nettype wire
