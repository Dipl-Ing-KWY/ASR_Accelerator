`default_nettype none
// Serial-load M7 storage: row-major A and K-major B, with synchronous reads.
module tile_ram (
    input wire logic clk,
    input wire logic wr_a, wr_b,
    input wire logic [$clog2(((p1006_reference_constants::TILE_M > p1006_reference_constants::TILE_N) ? p1006_reference_constants::TILE_M : p1006_reference_constants::TILE_N)*p1006_reference_constants::TILE_K/8)-1:0] wr_index,
    input wire logic [63:0] wr_data,
    input wire logic rd_en,
    input wire logic [$clog2(p1006_reference_constants::TILE_K)-1:0] rd_q,
    output logic [p1006_reference_constants::TILE_M*64-1:0] rd_a_words,
    output logic [127:0] rd_b_words
);
    import p1006_reference_constants::*;
    localparam integer A_ROW_WORDS = TILE_K / 8;
    localparam integer B_WORDS_PER_K = TILE_N / 8;

    genvar row;
    generate for (row=0; row<TILE_M; row=row+1) begin: a_rows
        (* ram_style = "distributed" *) logic [63:0] mem [0:A_ROW_WORDS-1];
        always_ff @(posedge clk) begin
            if (wr_a && (wr_index / A_ROW_WORDS) == row)
                mem[wr_index % A_ROW_WORDS] <= wr_data;
            if (rd_en)
                rd_a_words[row*64 +: 64] <= mem[rd_q / 8];
        end
    end endgenerate

    genvar half;
    generate for (half=0; half<B_WORDS_PER_K; half=half+1) begin: b_halves
        (* ram_style = "block" *) logic [63:0] mem [0:TILE_K-1];
        always_ff @(posedge clk) begin
            if (wr_b && (wr_index % B_WORDS_PER_K) == half)
                mem[wr_index / B_WORDS_PER_K] <= wr_data;
            if (rd_en)
                rd_b_words[half*64 +: 64] <= mem[rd_q];
        end
    end endgenerate
    generate if (B_WORDS_PER_K == 1) begin: single_b_half
        always_ff @(posedge clk)
            if (rd_en) rd_b_words[127:64] <= '0;
    end endgenerate
endmodule
`default_nettype wire
