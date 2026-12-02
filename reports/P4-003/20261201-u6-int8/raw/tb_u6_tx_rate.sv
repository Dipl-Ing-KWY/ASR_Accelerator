`timescale 1ns/1ps
`default_nettype none
module tb_u6_tx_rate;
    import p1006_reference_constants::*;
    localparam integer WORDS = TILE_M*TILE_N;
    logic clk_compute = 0;
    always #5 clk_compute = ~clk_compute;
    logic rst_compute = 1, cancel = 0, start_valid = 0;
    wire start_ready;
    logic [$clog2(WORDS+1)-1:0] start_words = 0;
    wire rd_en;
    wire [$clog2((WORDS+1)/2)-1:0] rd_pair_addr;
    logic rd_valid = 0;
    logic [63:0] rd_data = 0;
    wire m_axis_tvalid, m_axis_tlast, tx_done, fault, quiescent;
    logic m_axis_tready = 0;
    wire [63:0] m_axis_tdata;
    wire [7:0] m_axis_tkeep;
    wire [$clog2(4*WORDS+1)-1:0] tx_bytes;
    integer clk_index = 0, reads = 0;
    bit require_ii1;

    axis_tx_packer dut (.*);

    function automatic [31:0] word_at(input integer index);
        return (32'hf02a_b630 + 32'h0801_0231*index) ^ (index >> 1);
    endfunction

    always @(posedge clk_compute) begin
        clk_index <= clk_index + 1;
        rd_valid <= rd_en;
        if (rst_compute) reads <= 0;
        else if (rd_en) begin
            if (rd_pair_addr != reads) $fatal(1, "read address %0d expected %0d", rd_pair_addr, reads);
            rd_data <= {word_at(2*rd_pair_addr+1), word_at(2*rd_pair_addr)};
            reads <= reads + 1;
        end
    end

    task automatic reset;
        @(negedge clk_compute);
        rst_compute = 1;
        @(negedge clk_compute);
        rst_compute = 0;
    endtask

    task automatic start_frame(input integer words);
        @(negedge clk_compute);
        if (!start_ready) $fatal(1, "start not ready");
        start_words = words;
        start_valid = 1;
        @(negedge clk_compute);
        start_valid = 0;
    endtask

    task automatic frame(input integer words, input bit stalls);
        integer beat, first_fire, last_fire, iteration, pairs;
        logic [63:0] expected_pair;
        logic [72:0] held;
        bit must_hold;
        pairs = (words + 1)/2;
        reset();
        start_frame(words);
        beat = 0;
        iteration = 0;
        first_fire = -1;
        last_fire = -1;
        must_hold = 0;
        while (beat < pairs) begin
            m_axis_tready = !stalls || ((iteration % 13) >= 5);
            @(posedge clk_compute);
            if (must_hold && (!m_axis_tvalid || {m_axis_tdata,m_axis_tkeep,m_axis_tlast} !== held))
                $fatal(1,"backpressure changed the presented beat");
            must_hold = m_axis_tvalid && !m_axis_tready;
            held = {m_axis_tdata,m_axis_tkeep,m_axis_tlast};
            if (m_axis_tvalid && m_axis_tready) begin
                expected_pair = {(2*beat+1 < words ? word_at(2*beat+1) : 32'b0),word_at(2*beat)};
                if (m_axis_tdata !== expected_pair ||
                    m_axis_tkeep !== ((2*beat+1 < words) ? 8'hff : 8'h0f) ||
                    m_axis_tlast !== (beat+1 == pairs))
                    $fatal(1,"bad beat %0d of %0d",beat,pairs);
                if (beat == 0) first_fire = clk_index;
                if (require_ii1 && !stalls && beat > 0 && clk_index != last_fire+1)
                    $fatal(1,"no-stall gap = %0d",clk_index-last_fire);
                last_fire = clk_index;
                beat++;
            end
            #1;
            if (fault || tx_done !== (beat == pairs)) $fatal(1,"bad TX termination");
            @(negedge clk_compute);
            iteration++;
            if (iteration > 8*pairs+10) $fatal(1,"TX hung");
        end
        if (tx_bytes !== 4*words || reads != pairs || !quiescent)
            $fatal(1,"byte/address count or quiescence mismatch");
        $display("PASS words=%0d stalls=%0d beats=%0d first_to_last_cycles=%0d",
                 words,stalls,beat,last_fire-first_fire+1);
        m_axis_tready = 0;
    endtask

    task automatic cancel_full(input bit simultaneous_ready);
        logic [72:0] held;
        reset();
        start_frame(WORDS);
        while (!m_axis_tvalid) @(negedge clk_compute);
        held = {m_axis_tdata,m_axis_tkeep,m_axis_tlast};
        repeat (8) @(negedge clk_compute);
        cancel = 1;
        m_axis_tready = simultaneous_ready;
        @(negedge clk_compute);
        cancel = 0;
        if (!simultaneous_ready) begin
            if (!m_axis_tvalid || {m_axis_tdata,m_axis_tkeep,m_axis_tlast} !== held)
                $fatal(1,"cancel dropped the already presented beat");
            m_axis_tready = 1;
            @(negedge clk_compute);
        end
        repeat (5) begin
            @(negedge clk_compute);
            if (m_axis_tvalid || tx_done || rd_en) $fatal(1,"uncommitted beat escaped cancel");
        end
        if (!quiescent || tx_bytes !== 8) $fatal(1,"cancel accounting incorrect");
        $display("PASS deep_stall_then_cancel ready_on_cancel=%0d prefetch_reads=%0d",
                 simultaneous_ready,reads);
        m_axis_tready = 0;
    endtask

    initial begin
        require_ii1 = $test$plusargs("require_ii1");
        frame(WORDS, 0);
        frame(WORDS-1, 1);
        frame(1, 0);
        cancel_full(0);
        cancel_full(1);
        $finish;
    end
    initial begin #100000; $fatal(1,"watchdog"); end
endmodule
`default_nettype wire
