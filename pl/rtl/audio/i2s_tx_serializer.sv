`default_nettype none

module i2s_tx_serializer (
    input wire logic clk, rst_n, lrck, run, stop,
    input wire logic frame_valid,
    input wire logic [31:0] frame_data,
    input wire logic frame_last,
    output logic frame_ready, sd, done, stopped, fault,
    output logic [23:0] sent
);
    logic last_lrck, baseline, playing, stop_pending, final_frame;
    logic [4:0] slot_edge;
    logic [15:0] right_word, shift_word;
    logic next_sd;
    wire transition = baseline && (last_lrck != lrck);
    wire left_edge = transition && !lrck;
    wire terminal = done || stopped || fault;

    assign frame_ready = rst_n && run && !terminal && !stop &&
                         !stop_pending && left_edge &&
                         (!playing || (slot_edge == 31 && !final_frame));

    // The codec samples on the rising edge. Keep the output stable across it.
    always_ff @(negedge clk or negedge rst_n) begin
        if (!rst_n) sd <= 0;
        else sd <= next_sd;
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            last_lrck <= 0; baseline <= 0;
            playing <= 0; stop_pending <= 0; final_frame <= 0;
            slot_edge <= 0; right_word <= 0; shift_word <= 0; next_sd <= 0;
            sent <= 0; done <= 0; stopped <= 0; fault <= 0;
        end else begin
            last_lrck <= lrck;
            baseline <= 1;
            next_sd <= 0;
            if (stop) stop_pending <= 1;
            if ((stop || stop_pending) && !playing && !done) stopped <= 1;

            if (frame_ready) begin
                if (playing) sent <= sent + 1'b1;
                if (frame_valid) begin
                    playing <= 1;
                    final_frame <= frame_last;
                    right_word <= frame_data[31:16];
                    next_sd <= frame_data[15];
                    shift_word <= {frame_data[14:0], 1'b0};
                    slot_edge <= 0;
                end else begin
                    fault <= 1;
                    playing <= 0;
                end
            end else if (playing) begin
                if (transition) begin
                    slot_edge <= 0;
                    if (slot_edge != 31) begin
                        fault <= 1;
                        playing <= 0;
                    end else if (lrck) begin
                        next_sd <= right_word[15];
                        shift_word <= {right_word[14:0], 1'b0};
                    end else begin
                        sent <= sent + 1'b1;
                        playing <= 0;
                        if (stop || stop_pending) stopped <= 1;
                        else if (final_frame) done <= 1;
                        else fault <= 1;
                    end
                end else if (slot_edge == 31) begin
                    fault <= 1;
                    playing <= 0;
                end else begin
                    slot_edge <= slot_edge + 1'b1;
                    if (slot_edge < 15) begin
                        next_sd <= shift_word[15];
                        shift_word <= {shift_word[14:0], 1'b0};
                    end
                end
            end
        end
    end
endmodule

`default_nettype wire
