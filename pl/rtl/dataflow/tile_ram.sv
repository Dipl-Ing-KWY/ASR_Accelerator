`default_nettype none
// Eight independent A row banks and one B bank. Payload is deliberately not reset.
module tile_ram (
    input wire logic clk, wr_a, wr_b,
    input wire logic [5:0] wr_index,
    input wire logic [63:0] wr_data,
    input wire logic rd_en,
    input wire logic [5:0] rd_q,
    output logic [511:0] rd_a_words,
    output logic [63:0] rd_b_word
);
    import p1006_reference_constants::*;
    genvar g;
    generate for (g=0; g<TILE_M; g=g+1) begin: rows
        (* ram_style = "distributed" *) logic [63:0] mem [0:TILE_K/AXIS_BYTES-1];
        always_ff @(posedge clk) begin
            if (wr_a && wr_index[5:3] == g) mem[wr_index[2:0]] <= wr_data;
            if (rd_en) rd_a_words[g*64 +: 64] <= mem[rd_q[5:3]];
        end
    end endgenerate
    (* ram_style = "block" *) logic [63:0] b_mem [0:TILE_K-1];
    always_ff @(posedge clk) begin
        if (wr_b) b_mem[wr_index] <= wr_data;
        if (rd_en) rd_b_word <= b_mem[rd_q];
    end
endmodule
`default_nettype wire
