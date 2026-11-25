// I2S serial receiver for one selected LRCK level.
// capture_enable and reset release must already be synchronized to bclk.
module i2s_rx #(
    parameter integer SAMPLE_BITS    = 0,
    parameter integer SLOT_EDGES     = 0,
    parameter integer MSB_DELAY      = 0,
    parameter integer INDEX_BITS     = 1,
    parameter bit     CHANNEL_LEVEL  = 1'b0,
    parameter bit     SAMPLE_FALLING = 1'b0
) (
    input  logic                          bclk,
    input  logic                          rst_n,
    input  logic                          capture_enable,
    input  logic                          lrck,
    input  logic                          sd,
    input  logic                          fifo_full,

    output logic                          fifo_wr_en,
    output logic signed [31:0]            fifo_pcm,
    output logic [INDEX_BITS-1:0]         fifo_index,

    output logic [INDEX_BITS-1:0]         source_count,
    output logic [INDEX_BITS-1:0]         drop_count,
    output logic [INDEX_BITS-1:0]         first_gap_index,
    output logic                          framing_fault,
    output logic                          overflow_fault,
    output logic                          counters_saturated
);

    localparam integer EDGE_COUNT_BITS =
        (SLOT_EDGES < 2) ? 1 : $clog2(SLOT_EDGES + 1);

    logic lrck_baseline_valid;
    logic slot_active;
    logic last_lrck;
    logic slot_level;
    logic [EDGE_COUNT_BITS-1:0] edge_index;
    logic [31:0] shift_register;
    logic gap_recorded;
    logic sequence_exhausted;

    logic lrck_transition;
    logic [EDGE_COUNT_BITS-1:0] next_edge_index;
    logic frame_error_now;
    logic current_slot_valid;
    logic [EDGE_COUNT_BITS-1:0] current_bit_index;
    logic current_channel_selected;
    logic capture_bit_now;
    logic sample_complete_now;
    logic [31:0] completed_word;
    logic signed [31:0] extended_sample;

    function automatic logic signed [31:0] sign_extend_sample(
        input logic [31:0] word
    );
        integer bit_number;
        begin
            sign_extend_sample = word;
            if ((SAMPLE_BITS > 0) && (SAMPLE_BITS < 32)) begin
                for (bit_number = SAMPLE_BITS; bit_number < 32;
                     bit_number = bit_number + 1) begin
                    sign_extend_sample[bit_number] = word[SAMPLE_BITS-1];
                end
            end
        end
    endfunction

    always_comb begin
        lrck_transition = (lrck != last_lrck);
        next_edge_index = edge_index + 1'b1;
        frame_error_now = 1'b0;
        current_slot_valid = 1'b0;
        current_bit_index = '0;

        if (capture_enable && lrck_baseline_valid) begin
            if (slot_active) begin
                if (lrck_transition) begin
                    frame_error_now = (next_edge_index != SLOT_EDGES);
                    current_slot_valid = !frame_error_now;
                    current_bit_index = '0;
                end else begin
                    frame_error_now = (next_edge_index >= SLOT_EDGES);
                    current_slot_valid = !frame_error_now;
                    current_bit_index = next_edge_index;
                end
            end else if (lrck_transition) begin
                // The first boundary after enable establishes the slot start.
                current_slot_valid = 1'b1;
                current_bit_index = '0;
            end
        end

        if (current_slot_valid && lrck_transition) begin
            current_channel_selected = (lrck == CHANNEL_LEVEL);
        end else begin
            current_channel_selected = (slot_level == CHANNEL_LEVEL);
        end

        capture_bit_now = current_slot_valid && current_channel_selected &&
                          (current_bit_index >= MSB_DELAY) &&
                          (current_bit_index < (MSB_DELAY + SAMPLE_BITS));
        sample_complete_now = capture_bit_now &&
                              (current_bit_index ==
                               (MSB_DELAY + SAMPLE_BITS - 1));
        completed_word = {shift_register[30:0], sd};
        extended_sample = sign_extend_sample(completed_word);

        fifo_wr_en = rst_n && sample_complete_now && !frame_error_now &&
                     !framing_fault && !fifo_full &&
                     !sequence_exhausted;
        fifo_pcm = fifo_wr_en ? extended_sample : 32'sd0;
        fifo_index = source_count;
    end

    task automatic start_slot(input logic new_level);
        begin
            slot_active <= 1'b1;
            slot_level <= new_level;
            edge_index <= '0;
            shift_register <= '0;
        end
    endtask

    task automatic record_sample_event;
        begin
            if (sequence_exhausted) begin
                counters_saturated <= 1'b1;
            end else begin
                if (fifo_full) begin
                    overflow_fault <= 1'b1;
                    if (!gap_recorded) begin
                        first_gap_index <= source_count;
                        gap_recorded <= 1'b1;
                    end
                    if (&drop_count) begin
                        counters_saturated <= 1'b1;
                    end else begin
                        drop_count <= drop_count + 1'b1;
                        if (drop_count == {INDEX_BITS{1'b1}} - 1'b1) begin
                            counters_saturated <= 1'b1;
                        end
                    end
                end

                if (&source_count) begin
                    // The current sample used the final representable index.
                    // Block future submissions rather than repeating it.
                    sequence_exhausted <= 1'b1;
                    counters_saturated <= 1'b1;
                end else begin
                    source_count <= source_count + 1'b1;
                    if (source_count == {INDEX_BITS{1'b1}} - 1'b1) begin
                        counters_saturated <= 1'b1;
                    end
                end
            end
        end
    endtask

    task automatic sample_edge_step;
        begin
            if (!capture_enable) begin
                // Diagnostics are sticky. Discard the partial slot and require
                // a new LRCK baseline before accepting another sample.
                lrck_baseline_valid <= 1'b0;
                slot_active <= 1'b0;
                edge_index <= '0;
                shift_register <= '0;
            end else if (!lrck_baseline_valid) begin
                last_lrck <= lrck;
                lrck_baseline_valid <= 1'b1;
                slot_active <= 1'b0;
                edge_index <= '0;
                shift_register <= '0;
            end else if (framing_fault) begin
                slot_active <= 1'b0;
            end else if (slot_active && frame_error_now) begin
                framing_fault <= 1'b1;
                slot_active <= 1'b0;
            end else begin
                last_lrck <= lrck;
                if (!slot_active) begin
                    if (lrck_transition) begin
                        start_slot(lrck);
                    end
                end else if (lrck_transition) begin
                    start_slot(lrck);
                end else begin
                    edge_index <= next_edge_index;
                end

                if (capture_bit_now) begin
                    shift_register <= {shift_register[30:0], sd};
                end
                if (sample_complete_now) begin
                    record_sample_event();
                end
            end
        end
    endtask

    generate
        if (SAMPLE_FALLING) begin : gen_negedge_sampler
            always_ff @(negedge bclk or negedge rst_n) begin
                if (!rst_n) begin
                    lrck_baseline_valid <= 1'b0;
                    slot_active <= 1'b0;
                    last_lrck <= 1'b0;
                    slot_level <= 1'b0;
                    edge_index <= '0;
                    shift_register <= '0;
                    source_count <= '0;
                    drop_count <= '0;
                    first_gap_index <= '0;
                    framing_fault <= 1'b0;
                    overflow_fault <= 1'b0;
                    counters_saturated <= 1'b0;
                    gap_recorded <= 1'b0;
                    sequence_exhausted <= 1'b0;
                end else begin
                    sample_edge_step();
                end
            end
        end else begin : gen_posedge_sampler
            always_ff @(posedge bclk or negedge rst_n) begin
                if (!rst_n) begin
                    lrck_baseline_valid <= 1'b0;
                    slot_active <= 1'b0;
                    last_lrck <= 1'b0;
                    slot_level <= 1'b0;
                    edge_index <= '0;
                    shift_register <= '0;
                    source_count <= '0;
                    drop_count <= '0;
                    first_gap_index <= '0;
                    framing_fault <= 1'b0;
                    overflow_fault <= 1'b0;
                    counters_saturated <= 1'b0;
                    gap_recorded <= 1'b0;
                    sequence_exhausted <= 1'b0;
                end else begin
                    sample_edge_step();
                end
            end
        end
    endgenerate

`ifndef SYNTHESIS
    initial begin
        if (INDEX_BITS < 1) begin
            $fatal(1, "i2s_rx INDEX_BITS must be at least 1");
        end
        if ((SAMPLE_BITS < 1) || (SAMPLE_BITS > 32)) begin
            $fatal(1, "i2s_rx SAMPLE_BITS must be in 1..32");
        end
        if (SLOT_EDGES < 1) begin
            $fatal(1, "i2s_rx SLOT_EDGES must be positive");
        end
        if ((MSB_DELAY < 0) || (MSB_DELAY + SAMPLE_BITS > SLOT_EDGES)) begin
            $fatal(1, "i2s_rx slot does not contain the configured sample");
        end
    end
`endif

endmodule
