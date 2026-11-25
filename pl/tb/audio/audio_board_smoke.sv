// Synthetic board smoke profile only: deployable=false. No codec or pins.
// 50 MHz clk / 8 = 6.25 MHz sample clock; 16 edges per LRCK slot.
// start is an active level: low resets the DUT and restarts the check.
module audio_board_smoke (
    input wire clk, input wire start,
    output wire done, output wire pass, output wire [31:0] signature
);
    reg [1:0] divider = 0;
    reg sample_clk = 0;
    always @(posedge clk) begin
        if (divider == 3) begin
            divider <= 0;
            sample_clk <= ~sample_clk;
        end else divider <= divider + 1'b1;
    end

    // Change LRCK and serial data on the opposite edge from the receiver.
    // e0 is the LRCK transition; e1..e8 carry the signed sample MSB first.
    reg [3:0] slot_edge = 15;
    reg lrck = 1;
    reg sd = 0;
    reg [7:0] sample_word = 8'h80;
    reg sequence_enable;
    (* ASYNC_REG = "TRUE" *) reg [1:0] enable_sync;
    always @(negedge sample_clk or negedge start) begin
        if (!start) begin
            slot_edge <= 15;
            lrck <= 1;
            sd <= 0;
            sample_word <= 8'h80;
            enable_sync <= 0;
        end else begin
            enable_sync <= {enable_sync[0], sequence_enable};
            if (slot_edge == 15) begin
            slot_edge <= 0;
            lrck <= ~lrck;
            sd <= 0;
            if (lrck && enable_sync[1])
                sample_word <= {~sample_word[7], sample_word[6:0] + 7'd1};
        end else begin
            slot_edge <= slot_edge + 1'b1;
            if (slot_edge < 8) begin
                if (!lrck) sd <= sample_word[7-slot_edge];
                else sd <= 8'h55 >> (7-slot_edge);
            end else sd <= 0;
            end
        end
    end

    wire [2:0] state;
    wire fault_valid;
    wire [3:0] first_fault;
    wire axis_valid, axis_last;
    wire [31:0] axis_data;
    wire [3:0] axis_keep;
    wire snapshot_ready, snapshot_valid, snapshot_saturated;
    wire [31:0] snapshot_count, snapshot_drops, snapshot_gap;
    reg snapshot_request;
    audio_capture_top #(
        .SAMPLE_BITS(8), .SLOT_EDGES(16), .MSB_DELAY(1),
        .CHANNEL_LEVEL(1'b0), .INDEX_BITS(32), .PERIOD_SAMPLES(4),
        .FIFO_DEPTH(16), .USE_XPM(1'b1)
    ) capture (
        .clk_sample(sample_clk), .clk_audio(clk), .rst_n(start), .lrck(lrck), .sd(sd),
        .configure(state == 0), .start(state == 1), .stop(1'b0),
        .clear_fault(1'b0), .cancel(1'b0), .profile_valid(1'b1),
        .dma_armed(1'b1), .dma_stopped(1'b1), .restart_ready(1'b1),
        .external_clock_error(1'b0), .requested_epoch(64'd1),
        .state(state), .active_epoch(), .source_stopped(), .cleanup_done(),
        .fault_valid(fault_valid), .first_fault(first_fault),
        .snapshot_req_valid(snapshot_request), .snapshot_req_id(64'd1),
        .snapshot_rsp_ready(1'b1), .snapshot_req_ready(snapshot_ready),
        .snapshot_rsp_valid(snapshot_valid), .snapshot_rsp_id(), .snapshot_rsp_epoch(),
        .snapshot_source_count(snapshot_count), .snapshot_drop_count(snapshot_drops),
        .snapshot_first_gap_index(snapshot_gap), .snapshot_saturated(snapshot_saturated),
        .m_axis_tvalid(axis_valid), .m_axis_tready(1'b1), .m_axis_tdata(axis_data),
        .m_axis_tkeep(axis_keep), .m_axis_tlast(axis_last)
    );

    reg done_reg, pass_reg;
    reg [31:0] signature_reg;
    reg [19:0] timeout_count;
    reg [15:0] received;
    reg [7:0] previous_sample;
    reg snapshot_sent;
    reg sequence_started;
    reg [7:0] sequence_count;
    assign done = done_reg;
    assign pass = pass_reg;
    assign signature = signature_reg;

    always @(posedge clk or negedge start) begin
        if (!start) begin
            done_reg <= 0;
            pass_reg <= 0;
            signature_reg <= 0;
            timeout_count <= 0;
            received <= 0;
            previous_sample <= 0;
            snapshot_request <= 0;
            snapshot_sent <= 0;
            sequence_enable <= 0;
            sequence_started <= 0;
            sequence_count <= 0;
        end else if (!done_reg) begin
            timeout_count <= timeout_count + 1'b1;
            if (sequence_count >= 16 && !snapshot_sent) snapshot_request <= 1;
            if (snapshot_request && snapshot_ready) begin
                snapshot_request <= 0;
                snapshot_sent <= 1;
            end
            if (axis_valid) begin
                received <= received + 1'b1;
                previous_sample <= axis_data[7:0];
                sequence_enable <= 1;
                if (axis_data[7:0] != previous_sample && received != 0)
                    sequence_started <= 1;
                if (sequence_started || (received != 0 && axis_data[7:0] != previous_sample))
                    sequence_count <= sequence_count + 1'b1;
            end
            // Error signatures identify timeout, capture fault, stream, snapshot.
            if (fault_valid) begin
                done_reg <= 1;
                signature_reg <= 32'hE1000000 | first_fault;
            end else if (axis_valid &&
                (axis_keep != 4'hf || axis_last != (received[1:0] == 3) ||
                 axis_data[31:8] != {24{axis_data[7]}} ||
                 (received == 0 && axis_data[7:0] != 8'h80) ||
                 (received != 0 && (sequence_started || axis_data[7:0] != 8'h80) &&
                  axis_data[7:0] != {~previous_sample[7], previous_sample[6:0] + 7'd1}))) begin
                done_reg <= 1;
                signature_reg <= 32'hE2000000 | received;
            end else if (snapshot_valid) begin
                done_reg <= 1;
                if (snapshot_sent && sequence_count >= 16 && snapshot_drops == 0 &&
                    !snapshot_saturated && snapshot_count >= 16) begin
                    pass_reg <= 1;
                    signature_reg <= 32'h4D315041;
                end else signature_reg <= 32'hE3000000;
            end else if (&timeout_count) begin
                done_reg <= 1;
                signature_reg <= 32'hE4000000 | received;
            end
        end
    end
endmodule

