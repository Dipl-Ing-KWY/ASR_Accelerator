`default_nettype none
// Sixteen synchronous row banks: each 64-bit write stores eight adjacent K bytes.
module m7_a_panel_cache #(
    parameter integer M_ROWS = 16,
    parameter integer PANEL_WORDS = 304
) (
    input wire logic clk,
    input wire logic wr_en,
    input wire logic [$clog2(M_ROWS)-1:0] wr_row,
    input wire logic [$clog2(PANEL_WORDS)-1:0] wr_addr,
    input wire logic [63:0] wr_data,
    input wire logic rd_en,
    input wire logic [$clog2(PANEL_WORDS)-1:0] rd_addr,
    output logic [M_ROWS*64-1:0] rd_rows
);
    genvar row;
    generate for (row=0; row<M_ROWS; row=row+1) begin: row_bank
        (* ram_style = "block" *) logic [63:0] mem [0:PANEL_WORDS-1];
        always_ff @(posedge clk) begin
            if (wr_en && wr_row == row)
                mem[wr_addr] <= wr_data;
            if (rd_en)
                rd_rows[row*64 +: 64] <= mem[rd_addr];
        end
    end endgenerate
endmodule
`default_nettype wire
