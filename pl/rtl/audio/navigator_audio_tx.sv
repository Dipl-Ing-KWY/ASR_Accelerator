`default_nettype none

module navigator_audio_tx (
    input wire logic axi_clk, axi_reset, bclk, lrck,
    input wire logic [31:0] control,
    output wire logic [31:0] status,
    input wire logic codec_ready, codec_busy, codec_fault, dac_unmuted,
    output wire logic dac_play, dac_data,
    input wire logic [31:0] axis_data,
    input wire logic [3:0] axis_keep,
    input wire logic axis_valid, axis_last,
    output wire logic axis_ready
);
    wire armed = control[31];
    wire stop_command = control[30];
    wire discard_input = control[29];
    wire [23:0] target = control[23:0];
    wire fifo_reset = axi_reset || !armed;
    wire fifo_full, fifo_ready, word_valid, word_last, word_ready;
    wire [31:0] word;
    wire done_bclk, stopped_bclk, fault_bclk;
    wire [23:0] sent_bclk;
    logic packet_fault, packet_complete, transfer_enabled;
    logic run_axi, stop_axi;
    logic [23:0] accepted;
    (* ASYNC_REG = "TRUE" *) logic [1:0] bclk_reset = 2'b11;
    (* ASYNC_REG = "TRUE" *) logic [1:0] run_sync, stop_sync;
    (* ASYNC_REG = "TRUE" *) logic [2:0] flags_meta, flags_axi;
    logic [2:0] flags_bclk;
    logic [23:0] gray_bclk;
    (* ASYNC_REG = "TRUE" *) logic [23:0] gray_meta, gray_axi;
    wire done_axi = flags_axi[2];
    wire stopped_axi = flags_axi[1];
    wire fault_axi = flags_axi[0] || packet_fault || codec_fault;
    wire configured = target != 0 && target <= 480000 && control[28:24] == 0 &&
                      (!discard_input || stop_command);
    wire prefilled = accepted >= (target < 64 ? target : 24'd64);
    wire format_ok = axis_keep == 4'hf && (axis_last == (accepted == target - 1'b1));
    wire muted = codec_ready && !codec_busy && !codec_fault && !dac_unmuted;
    wire receive_enabled = !fifo_reset && !packet_fault && !packet_complete;
    wire fifo_accept = receive_enabled && transfer_enabled && fifo_ready &&
                       !fifo_full && !stop_command;

    function automatic [23:0] decode_gray(input [23:0] value);
        integer i;
        begin
            decode_gray[23] = value[23];
            for (i = 22; i >= 0; i = i - 1)
                decode_gray[i] = decode_gray[i+1] ^ value[i];
        end
    endfunction

    assign dac_play = armed && configured && prefilled && codec_ready &&
                      !stop_command && !fault_axi && !done_axi && !stopped_axi;
    // A stop can close the audio FIFO while the DMA still owes a packet tail.
    assign axis_ready = fifo_accept || (receive_enabled && discard_input && stop_command);
    assign status = {4'he, codec_ready && !codec_fault && !axi_reset && (!armed || fifo_ready),
                     done_axi && muted,
                     stopped_axi && muted && (!discard_input || packet_complete), fault_axi,
                     decode_gray(gray_axi)};

    always_ff @(posedge axi_clk) begin
        if (fifo_reset) begin
            accepted <= 0;
            packet_fault <= 0;
            packet_complete <= 0;
            transfer_enabled <= 0;
            run_axi <= 0;
            stop_axi <= 0;
            flags_meta <= 0; flags_axi <= 0;
            gray_meta <= 0; gray_axi <= 0;
        end else begin
            flags_meta <= flags_bclk;
            flags_axi <= flags_meta;
            gray_meta <= gray_bclk;
            gray_axi <= gray_meta;
            transfer_enabled <= configured && codec_ready && !fault_axi;
            run_axi <= dac_play && dac_unmuted && !codec_busy;
            stop_axi <= stop_command || fault_axi;
            if (!configured) packet_fault <= 1;
            if (axis_valid && axis_ready) begin
                if (!format_ok) packet_fault <= 1;
                else begin
                    accepted <= accepted + 1'b1;
                    packet_complete <= axis_last;
                end
            end
        end
    end

    always_ff @(posedge bclk or posedge fifo_reset) begin
        if (fifo_reset) bclk_reset <= 2'b11;
        else bclk_reset <= {bclk_reset[0], 1'b0};
    end
    always_ff @(posedge bclk) begin
        if (bclk_reset[1]) begin
            run_sync <= 0; stop_sync <= 0; gray_bclk <= 0; flags_bclk <= 0;
        end else begin
            run_sync <= {run_sync[0], run_axi};
            stop_sync <= {stop_sync[0], stop_axi};
            gray_bclk <= sent_bclk ^ (sent_bclk >> 1);
            flags_bclk <= {done_bclk, stopped_bclk, fault_bclk};
        end
    end

    audio_cdc_fifo #(.INDEX_BITS(1), .DEPTH(256)) frames (
        .wr_clk(axi_clk), .rd_clk(bclk), .rst(fifo_reset),
        .wr_en(axis_valid && fifo_accept && format_ok), .wr_pcm(axis_data),
        .wr_index(axis_last), .wr_full(fifo_full), .wr_ready(fifo_ready),
        .rd_ready(word_ready), .rd_valid(word_valid), .rd_pcm(word),
        .rd_index(word_last), .rd_ready_for_capture()
    );

    i2s_tx_serializer serializer (
        .clk(bclk), .rst_n(!bclk_reset[1]), .lrck(lrck), .run(run_sync[1]),
        .stop(stop_sync[1]), .frame_valid(word_valid), .frame_data(word),
        .frame_last(word_last), .frame_ready(word_ready), .sd(dac_data),
        .done(done_bclk), .stopped(stopped_bclk), .fault(fault_bclk), .sent(sent_bclk)
    );
endmodule

// W0 playback reset distribution stage. The request is generated only after
// the complete existing audio lock synchronizer. Assertion remains
// asynchronous (including when audio_clk is stopped); release is registered
// on the first local audio_clk edge after the request is removed.
module navigator_w0_tx_reset (
    input  wire clk,
    input  wire reset_request,
    output logic reset_out = 1'b1
);
    always_ff @(posedge clk or posedge reset_request) begin
        if (reset_request)
            reset_out <= 1'b1;
        else
            reset_out <= 1'b0;
    end
endmodule

`default_nettype wire
