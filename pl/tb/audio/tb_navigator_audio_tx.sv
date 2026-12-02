`timescale 1ns/1ps

// Contract-level wrapper test using a functional-only XPM stand-in. This
// checks packet/prefill, mute gating, public frame count, and serial output;
// it does not model metastability or replace vendor XPM simulation.
module xpm_fifo_async #(
    parameter FIFO_MEMORY_TYPE = "auto",
    parameter integer FIFO_WRITE_DEPTH = 16,
    parameter integer WRITE_DATA_WIDTH = 96,
    parameter integer READ_DATA_WIDTH = 96,
    parameter READ_MODE = "std",
    parameter integer FIFO_READ_LATENCY = 1,
    parameter integer CDC_SYNC_STAGES = 2,
    parameter integer FULL_RESET_VALUE = 1,
    parameter USE_ADV_FEATURES = "1000",
    parameter integer SIM_ASSERT_CHK = 1
) (
    input wire sleep, rst, wr_clk, rd_clk, wr_en, rd_en,
    input wire [WRITE_DATA_WIDTH-1:0] din,
    input wire injectsbiterr, injectdbiterr,
    output wire full, empty, wr_rst_busy, rd_rst_busy,
    output reg [READ_DATA_WIDTH-1:0] dout,
    output reg data_valid,
    output wire prog_full, prog_empty, wr_data_count, rd_data_count,
    output wire overflow, underflow, almost_full, almost_empty, wr_ack,
    output wire sbiterr, dbiterr
);
    reg [WRITE_DATA_WIDTH-1:0] memory [0:FIFO_WRITE_DEPTH-1];
    integer write_pointer = 0;
    integer read_pointer = 0;
    wire [31:0] occupancy = write_pointer - read_pointer;

    assign full = occupancy >= FIFO_WRITE_DEPTH;
    assign empty = occupancy == 0;
    assign wr_rst_busy = rst;
    assign rd_rst_busy = rst;
    assign prog_full = full;
    assign prog_empty = empty;
    assign wr_data_count = 1'b0;
    assign rd_data_count = 1'b0;
    assign overflow = 1'b0;
    assign underflow = 1'b0;
    assign almost_full = full;
    assign almost_empty = empty;
    assign wr_ack = 1'b0;
    assign sbiterr = 1'b0;
    assign dbiterr = 1'b0;

    always @(posedge wr_clk) begin
        if (rst) write_pointer <= 0;
        else if (wr_en && !full) begin
            memory[write_pointer % FIFO_WRITE_DEPTH] <= din;
            write_pointer <= write_pointer + 1;
        end
    end

    always @(posedge rd_clk) begin
        if (rst) begin
            read_pointer <= 0;
            dout <= '0;
            data_valid <= 1'b0;
        end else begin
            data_valid <= rd_en && !empty;
            if (rd_en && !empty) begin
                dout <= memory[read_pointer % FIFO_WRITE_DEPTH];
                read_pointer <= read_pointer + 1;
            end
        end
    end
endmodule

module tb_navigator_audio_tx;
    reg axi_clk = 0;
    reg bclk = 0;
    always #5 axi_clk = ~axi_clk;
    always #8 bclk = ~bclk;

    reg axi_reset = 1;
    reg lrck = 1;
    reg [31:0] control = 0;
    wire [31:0] status;
    reg codec_ready = 1;
    reg codec_busy = 0;
    reg codec_fault = 0;
    reg dac_unmuted = 0;
    wire dac_play, dac_data, axis_ready;
    reg [31:0] axis_data = 0;
    reg [3:0] axis_keep = 4'hf;
    reg axis_valid = 0;
    reg axis_last = 0;

    integer slot_edges = 0;
    integer frame_accepts = 0;
    integer rising_index = 0;
    integer trace_count = 0;
    integer trace_fd = 0;
    reg capture_active = 0;
    reg [31:0] packet [0:3];
    string trace_path;
    reg discard_mode = 0;
    integer discard_accepts = 0;
    integer discard_fifo_pushes = 0;
    integer stop_prefix = 0;

    navigator_audio_tx dut (
        .axi_clk(axi_clk), .axi_reset(axi_reset), .bclk(bclk), .lrck(lrck),
        .control(control), .status(status), .codec_ready(codec_ready),
        .codec_busy(codec_busy), .codec_fault(codec_fault),
        .dac_unmuted(dac_unmuted), .dac_play(dac_play), .dac_data(dac_data),
        .axis_data(axis_data), .axis_keep(axis_keep), .axis_valid(axis_valid),
        .axis_last(axis_last), .axis_ready(axis_ready)
    );

    // Independent codec LRCK stimulus: 32 sampled rising edges per slot.
    always @(negedge bclk or posedge axi_reset) begin
        if (axi_reset) begin
            lrck <= 1'b1;
            slot_edges <= 0;
        end else if (slot_edges == 31) begin
            lrck <= ~lrck;
            slot_edges <= 0;
        end else begin
            slot_edges <= slot_edges + 1;
        end
    end

    always @(posedge axi_clk) begin
        if (!axi_reset && axis_valid && axis_ready) begin
            frame_accepts = frame_accepts + 1;
            if (discard_mode) begin
                discard_accepts = discard_accepts + 1;
                // The frozen contract requires that remaining input beats be
                // consumed without writing them into the stopped TX FIFO.
                if (dut.frames.wr_en) discard_fifo_pushes = discard_fifo_pushes + 1;
            end
        end
    end

    always @(posedge bclk) begin
        if (!axi_reset && capture_active) begin
            #1;
            $fdisplay(trace_fd, "rising,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%08x,%0d",
                rising_index, capture_active, lrck, dac_data, status[23:0],
                status[26], status[25], status[24], dac_play, axis_valid,
                axis_data, axis_last);
            rising_index = rising_index + 1;
            trace_count = trace_count + 1;
            if (trace_count == 257) capture_active = 0;
        end
    end

    task automatic send_frame(input [31:0] data, input bit last);
        integer waits;
        begin
            @(negedge axi_clk);
            axis_data = data;
            axis_last = last;
            axis_valid = 1;
            waits = 0;
            while (!axis_ready && waits < 1000) begin
                @(negedge axi_clk);
                waits = waits + 1;
            end
            if (!axis_ready) $fatal(1, "AXIS never became ready for packet frame");
            @(posedge axi_clk);
            #1;
            @(negedge axi_clk);
            axis_valid = 0;
        end
    endtask

    task automatic send_discard_frame(input [31:0] data, input bit last);
        begin
            @(negedge axi_clk);
            axis_data = data;
            axis_last = last;
            axis_valid = 1;
            if (!axis_ready) $fatal(1, "DRAIN_INPUT failed to keep TREADY high");
            @(posedge axi_clk);
            if (!axis_ready) $fatal(1, "DRAIN_INPUT stalled on a tail frame");
            #1;
            @(negedge axi_clk);
            axis_valid = 0;
        end
    endtask

    task automatic clear_and_wait_ready;
        begin
            @(negedge axi_clk);
            control = 0;
            axis_valid = 0;
            dac_unmuted = 0;
            codec_busy = 0;
            discard_mode = 0;
            repeat (8) @(negedge axi_clk);
            wait (status[27]);
            if (status[31:28] != 4'he) $fatal(1, "status version tag must be E: %08x", status);
        end
    endtask

    function automatic [31:0] numbered_frame(input integer index);
        begin
            numbered_frame = {~index[15:0], index[15:0]};
        end
    endfunction

    initial begin : run_test
        integer i;
        integer send_index;
        integer stop_tail_count;
        integer prefix_snapshot;
        if (!$value$plusargs("TRACE=%s", trace_path))
            $fatal(1, "missing +TRACE=<csv path>");
        trace_fd = $fopen(trace_path, "w");
        if (trace_fd == 0) $fatal(1, "cannot open output trace");
        $fdisplay(trace_fd,
            "edge_type,rising_index,capture_active,lrck,sd,sent,done,stopped,fault,run,frame_valid,frame_data,frame_last");
        packet[0] = 32'h7fff8000;
        packet[1] = 32'hdcbb1234;
        packet[2] = 32'h0000ffff;
        packet[3] = 32'haa5655aa;

        repeat (8) @(negedge axi_clk);
        axi_reset = 0;
        control = 32'h80000004; // armed, target = 4 complete frames
        wait (status[27]);
        if (status[31:28] != 4'he) $fatal(1, "status version tag must be E: %08x", status);
        repeat (2) @(negedge axi_clk);

        for (i = 0; i < 3; i = i + 1) begin
            send_frame(packet[i], 1'b0);
            if (dac_play) $fatal(1, "play enabled before min(N,64) prefill");
        end
        if (frame_accepts != 3 || status[23:0] != 0)
            $fatal(1, "prefill counters before final input beat mismatch");
        send_frame(packet[3], 1'b1);
        if (frame_accepts != 4) $fatal(1, "TLAST packet did not accept exactly four frames");
        wait (dac_play);
        if (dac_unmuted || status[23:0] != 0)
            $fatal(1, "prefill must arm play while muted and before any frame is sent");
        repeat (140) @(posedge bclk);
        #1;
        if (status[23:0] != 0 || status[24] || !dac_play)
            $fatal(1, "muted prefill sent frames or raised a fault");

        // Unmute well before the next left boundary; capture begins at that
        // boundary and includes the subsequent full-frame drain tick.
        wait (lrck == 1'b1 && slot_edges == 20);
        @(negedge bclk);
        dac_unmuted = 1;
        wait (lrck == 1'b0);
        capture_active = 1;
        wait (trace_count == 257);
        if (rising_index != 257) $fatal(1, "wrapper serial trace length mismatch");

        wait (status[23:0] == 4);
        if (status[24] || status[25] || status[26])
            $fatal(1, "fault/stopped/drained asserted before mute gate");
        if (dac_data !== 1'b0) $fatal(1, "SD did not idle low after the terminal frame");
        dac_unmuted = 0;
        wait (status[26]);
        if (status[23:0] != 4 || status[24] || status[25])
            $fatal(1, "drained+muted public status mismatch: %08x", status);
        if (frame_accepts != 4) $fatal(1, "wrapper accepted a frame after TLAST");
        $fclose(trace_fd);
        trace_fd = 0;

        // Preserve the existing malformed early-TLAST case.
        clear_and_wait_ready();
        frame_accepts = 0;
        control = 32'h80000004;
        wait (status[27]);
        send_frame(32'h24681357, 1'b1); // illegal: early TLAST at ordinal zero
        wait (status[24]);
        if (dac_play || status[23:0] != 0)
            $fatal(1, "early TLAST must fault before playback/count advance");

        // STOP + DRAIN_INPUT: fill the complete 256-frame FIFO while muted,
        // make one nonzero output prefix, refill the FIFO, then stop output
        // while accepting and discarding every remaining input through TLAST.
        clear_and_wait_ready();
        frame_accepts = 0;
        discard_accepts = 0;
        discard_fifo_pushes = 0;
        control = 32'h80000000 | 24'd300; // ARM, target 300 frames
        wait (status[27]);
        // The FIFO adapter can hold one standard-mode returned word in its
        // pending register, so effective write backpressure is at 257 total.
        for (i = 0; i < 257; i = i + 1)
            send_frame(numbered_frame(i), 1'b0);
        if (frame_accepts != 257 || axis_ready || !dac_play || status[23:0] != 0)
            $fatal(1, "expected full FIFO with zero sent before unmute: accepts=%0d ready=%b occupancy=%0d wp=%0d rp=%0d wr_full=%b pending=%b status=%08x",
                   frame_accepts, axis_ready, dut.frames.use_vendor_fifo.fifo.occupancy,
                   dut.frames.use_vendor_fifo.fifo.write_pointer, dut.frames.use_vendor_fifo.fifo.read_pointer,
                   dut.fifo_full, dut.frames.pending, status);
        dac_unmuted = 1;
        wait (status[23:0] >= 1);
        send_index = 257;
        // Refill until the FIFO backpressures again; the standard-mode adapter
        // may have returned more than one word while the serializer advances.
        while (axis_ready && send_index < 299) begin
            send_frame(numbered_frame(send_index), 1'b0);
            send_index = send_index + 1;
        end
        if (frame_accepts != send_index || axis_ready || send_index >= 299)
            $fatal(1, "expected FIFO refill/full before STOP: accepts=%0d next=%0d ready=%b",
                   frame_accepts, send_index, axis_ready);

        discard_mode = 1;
        @(negedge axi_clk);
        control = 32'he0000000 | 24'd300;
        #1;
        if (!axis_ready) $fatal(1, "STOP+DRAIN_INPUT must assert TREADY while FIFO is full");

        // Allow any in-flight serializer frame to finish. Then freeze the
        // public sent prefix and require it to remain unchanged during input
        // drain, even though the source is still presenting frames.
        repeat (130) @(posedge bclk);
        #1;
        stop_prefix = status[23:0];
        if (stop_prefix < 1 || stop_prefix > 3)
            $fatal(1, "unexpected stop prefix count %0d", stop_prefix);
        repeat (130) @(posedge bclk);
        #1;
        if (status[23:0] != stop_prefix || dac_play)
            $fatal(1, "sent prefix did not freeze after STOP: prefix=%0d status=%08x", stop_prefix, status);

        codec_busy = 1;
        stop_tail_count = 300 - send_index;
        for (i = send_index; i < 300; i = i + 1) begin
            send_discard_frame(numbered_frame(i), i == 299);
            if (status[23:0] != stop_prefix || status[25] || status[26] || status[24])
                $fatal(1, "terminal/count changed before tail completion at input %0d: %08x", i, status);
        end
        if (frame_accepts != 300 || discard_accepts != stop_tail_count || discard_fifo_pushes != 0)
            $fatal(1, "discard accounting mismatch total=%0d tail=%0d fifo_push=%0d",
                   frame_accepts, discard_accepts, discard_fifo_pushes);
        if (status[25] || status[26])
            $fatal(1, "STOPPED/DRAINED asserted before codec mute settled");
        dac_unmuted = 0;
        repeat (8) @(negedge axi_clk);
        if (status[25]) $fatal(1, "STOPPED_MUTED ignored codec busy during mute request");
        codec_busy = 0;
        wait (status[25]);
        if (status[31:28] != 4'he || status[23:0] != stop_prefix ||
            status[24] || status[26] || frame_accepts != 300 || discard_fifo_pushes != 0)
            $fatal(1, "STOPPED_MUTED/tail completion mismatch: %08x", status);
        $display("PASS STOP_DRAIN target=300 sent_prefix=%0d tail_start=%0d tail_consumed=%0d fifo_writes_after_stop=%0d status=%08x",
                 stop_prefix, send_index, stop_tail_count, discard_fifo_pushes, status);

        // A fresh ARM after the cancelled generation must play a complete
        // packet successfully, with reset counters and no stale FIFO word.
        clear_and_wait_ready();
        frame_accepts = 0;
        control = 32'h80000004;
        wait (status[27]);
        for (i = 0; i < 4; i = i + 1)
            send_frame(32'h34560000 | i, i == 3);
        if (frame_accepts != 4 || status[23:0] != 0)
            $fatal(1, "retry did not begin from a clean FIFO/counter epoch");
        wait (dac_play);
        dac_unmuted = 1;
        wait (status[23:0] == 4);
        if (status[24] || status[25] || status[26])
            $fatal(1, "retry asserted a terminal while unmuted");
        dac_unmuted = 0;
        wait (status[26]);
        if (status[31:28] != 4'he || status[23:0] != 4 || status[24] || status[25])
            $fatal(1, "retry final drain mismatch: %08x", status);
        $display("PASS RETRY frames=%0d status=%08x", frame_accepts, status);

        // Tail validation after STOP: a missing final TLAST is consumed as
        // malformed input but can never satisfy STOPPED_MUTED.
        clear_and_wait_ready();
        frame_accepts = 0;
        discard_accepts = 0;
        discard_fifo_pushes = 0;
        discard_mode = 0;
        control = 32'h80000000 | 24'd260;
        wait (status[27]);
        for (i = 0; i < 257; i = i + 1)
            send_frame(numbered_frame(i + 400), 1'b0);
        if (axis_ready) $fatal(1, "malformed-tail setup did not fill FIFO");
        discard_mode = 1;
        @(negedge axi_clk);
        control = 32'he0000000 | 24'd260;
        repeat (16) @(negedge axi_clk);
        if (status[25] || status[26])
            $fatal(1, "STOPPED_MUTED asserted before exact TLAST was consumed");
        for (i = 257; i < 259; i = i + 1) begin
            send_discard_frame(numbered_frame(i + 400), 1'b0);
            if (status[25] || status[26])
                $fatal(1, "terminal asserted before final tail ordinal");
        end
        send_discard_frame(numbered_frame(659), 1'b0); // final ordinal 259 lacks TLAST
        wait (status[24]);
        if (status[25] || status[26] || status[23:0] != 0 || discard_fifo_pushes != 0)
            $fatal(1, "malformed tail must fault without stopped/drained or frame output: %08x", status);
        $display("PASS MALFORMED_TAIL fault=%b stopped_muted=%b drained=%b count=%0d",
                 status[24], status[25], status[26], status[23:0]);

        $display("PASS: navigator_audio_tx prefill/TLAST/serial/stop-discard/frozen-prefix/mute-gate/retry/malformed-tail");
        $finish;
    end

    initial begin
        #1000000;
        $fatal(1, "navigator_audio_tx wrapper test timeout");
    end
endmodule
