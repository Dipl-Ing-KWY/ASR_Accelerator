`default_nettype none
// U4 sizing experiment. A/B scheduling and ownership live outside this RAM leaf.
module u4_panel_ram_probe (
    input wire logic clk,
    input wire logic a_wr_en, a_rd_en,
    input wire logic [3:0] a_wr_row,
    input wire logic [9:0] a_wr_addr, a_rd_addr,
    input wire logic [63:0] a_wr_data,
    output logic [1023:0] a_rows,
    input wire logic b_wr_en, b_wr_half, b_rd_en,
    input wire logic [11:0] b_wr_addr, b_rd_addr,
    input wire logic [63:0] b_wr_data,
    output logic [127:0] b_vector
);
    m7_a_panel_cache #(.M_ROWS(16), .PANEL_WORDS(608)) a_panels (
        .clk, .wr_en(a_wr_en), .wr_row(a_wr_row), .wr_addr(a_wr_addr),
        .wr_data(a_wr_data), .rd_en(a_rd_en), .rd_addr(a_rd_addr), .rd_rows(a_rows)
    );
    for (genvar bank=0; bank<2; bank++) begin : b_half
        (* ram_style="block" *) logic [63:0] mem [0:2431];
        always_ff @(posedge clk) begin
            if (b_wr_en && b_wr_half==bank) mem[b_wr_addr] <= b_wr_data;
            if (b_rd_en) b_vector[bank*64 +: 64] <= mem[b_rd_addr];
        end
    end
endmodule
`default_nettype wire
