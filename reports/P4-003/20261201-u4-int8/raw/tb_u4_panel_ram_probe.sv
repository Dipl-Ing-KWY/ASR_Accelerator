`timescale 1ns/1ps
module tb_u4_panel_ram_probe;
    logic clk=0;
    always #5 clk=~clk;
    logic a_wr_en=0, a_rd_en=0, b_wr_en=0, b_rd_en=0, b_wr_half=0;
    logic [3:0] a_wr_row=0;
    logic [9:0] a_wr_addr=0, a_rd_addr=0;
    logic [11:0] b_wr_addr=0, b_rd_addr=0;
    logic [63:0] a_wr_data=0, b_wr_data=0;
    wire [1023:0] a_rows;
    wire [127:0] b_vector;
    u4_panel_ram_probe dut (.*);
    function automatic [63:0] a_word(input int panel,row);
        return 64'h422a322304ba0123 ^ (64'(panel)<<50) ^ (64'(row)<<24);
    endfunction
    function automatic [63:0] b_word(input int k,half);
        return 64'hc2bf67c0123a078a ^ (64'(k)<<9) ^ (64'(half)<<48);
    endfunction
    initial begin
        for (int panel=0;panel<2;panel++)
            for (int row=0;row<16;row++) begin
                @(negedge clk);
                a_wr_en=1; a_wr_row=4'(row); a_wr_addr=10'(303+304*panel);
                a_wr_data=a_word(panel,row);
            end
        @(negedge clk);
        a_wr_en=0;
        for (int k=0;k<2432;k++)
            for (int half=0;half<2;half++) begin
                @(negedge clk);
                b_wr_en=1; b_wr_addr=12'(k); b_wr_half=1'(half);
                b_wr_data=b_word(k,half);
            end
        @(negedge clk);
        b_wr_en=0;
        for (int k=0;k<2432;k++) begin
            a_rd_en=1; a_rd_addr=10'(303+304*(k%2));
            b_rd_en=1; b_rd_addr=12'(k);
            @(posedge clk);
            #1;
            for (int row=0;row<16;row++)
                if (a_rows[64*row+:64] !== a_word(k%2,row))
                    $fatal(1,"A panel alias at k %0d row %0d",k,row);
            if (b_vector !== {b_word(k,1),b_word(k,0)}) $fatal(1,"B vector mismatch %0d",k);
            @(negedge clk);
        end
        $display("PASS U4 RAM 2432 consecutive vector reads, both A panels and B halves");
        $finish;
    end
endmodule
