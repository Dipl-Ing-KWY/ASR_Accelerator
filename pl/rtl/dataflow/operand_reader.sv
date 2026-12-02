`default_nettype none
// Two credits cover one synchronous RAM response and buffered MAC vectors.
module operand_reader #(
    parameter integer M_ROWS = p1006_reference_constants::TILE_M,
    parameter integer N_COLS = p1006_reference_constants::TILE_N,
    parameter bit W4_COMPACT = 1'b0,
    localparam integer B_GROUPS_PER_K = W4_COMPACT ? (N_COLS / 16) : (N_COLS / 8),
    localparam integer B_RAM_W = (B_GROUPS_PER_K * 64 < 128) ? 128 : B_GROUPS_PER_K * 64
) (
    input wire logic clk, rst, start, enable, stop,
    input wire logic [15:0] k_valid, m_valid, n_valid,
    output logic rd_en,
    output logic [$clog2(p1006_reference_constants::TILE_K)-1:0] rd_q,
    input wire logic [M_ROWS*64-1:0] rd_a_words,
    input wire logic [B_RAM_W-1:0] rd_b_words,
    output logic mac_valid, input wire logic mac_ready,
    output logic [15:0] mac_q,
    output logic [8*M_ROWS-1:0] mac_a,
    output logic [8*N_COLS-1:0] mac_b,
    output logic last_fire, drained
);
    import p1006_reference_constants::*;
    localparam integer Q_W = $clog2(TILE_K);
    logic [Q_W:0] next_q;
    logic [Q_W-1:0] pending_q;
    logic rd_pending, stopping;
    logic [8*M_ROWS-1:0] fifo_a [0:1];
    logic [8*N_COLS-1:0] fifo_b [0:1];
    logic [15:0] fifo_q [0:1];
    logic fifo_head, fifo_tail;
    logic [1:0] fifo_count;
    logic pop, push;
    logic [8*M_ROWS-1:0] assembled_a;
    logic [8*N_COLS-1:0] assembled_b;

    assign mac_valid = enable && !stop && fifo_count != 0;
    assign mac_q = fifo_q[fifo_head];
    assign mac_a = fifo_a[fifo_head];
    assign mac_b = fifo_b[fifo_head];
    assign pop = mac_valid && mac_ready;
    assign last_fire = pop && mac_q + 1'b1 == k_valid;
    assign rd_en = enable && !stop && next_q < k_valid &&
        ({1'b0,fifo_count} + rd_pending - pop < 2);
    assign rd_q = next_q[Q_W-1:0];
    assign push = enable && !stop && rd_pending;
    assign drained = !rd_pending;

    always_comb begin
        assembled_a = '0;
        assembled_b = '0;
        for (integer i=0; i<M_ROWS; i=i+1)
            if (i < m_valid)
                assembled_a[i*8 +: 8] = rd_a_words[i*64 + pending_q[2:0]*8 +: 8];
        for (integer i=0; i<N_COLS; i=i+1) begin
            if (i < n_valid) begin
                // Compact W4 stores even columns in low nibbles, then sign-extends each code.
                if (W4_COMPACT)
                    assembled_b[i*8 +: 8] = {{4{rd_b_words[i*4+3]}}, rd_b_words[i*4 +: 4]};
                else
                    assembled_b[i*8 +: 8] = rd_b_words[i*8 +: 8];
            end
        end
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            next_q <= '0;
            pending_q <= '0;
            rd_pending <= 1'b0;
            stopping <= 1'b0;
            fifo_count <= '0;
            fifo_head <= 1'b0;
            fifo_tail <= 1'b0;
        end else if (stop) begin
            // Keep an issued synchronous read tracked until its response edge.
            stopping <= 1'b1;
            fifo_count <= '0;
            if (stopping) rd_pending <= 1'b0;
        end else if (start) begin
            next_q <= '0;
            pending_q <= '0;
            rd_pending <= 1'b0;
            stopping <= 1'b0;
            fifo_count <= '0;
            fifo_head <= 1'b0;
            fifo_tail <= 1'b0;
        end else begin
            rd_pending <= rd_en;
            if (rd_en) begin
                pending_q <= next_q[Q_W-1:0];
                next_q <= next_q + 1'b1;
            end
            if (push) begin
                fifo_a[fifo_tail] <= assembled_a;
                fifo_b[fifo_tail] <= assembled_b;
                fifo_q[fifo_tail] <= {{(16-Q_W){1'b0}},pending_q};
                fifo_tail <= ~fifo_tail;
            end
            if (pop) fifo_head <= ~fifo_head;
            case ({push,pop})
                2'b10: fifo_count <= fifo_count + 1'b1;
                2'b01: fifo_count <= fifo_count - 1'b1;
                default: ;
            endcase
        end
    end
endmodule
`default_nettype wire
