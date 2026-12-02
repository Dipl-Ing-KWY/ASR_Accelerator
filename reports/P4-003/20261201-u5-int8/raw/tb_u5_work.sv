`timescale 1ns/1ps
`default_nettype none
module tb_u5_work;
    import p1006_reference_constants::*;
    logic clk_compute=0;
    always #5 clk_compute=~clk_compute;
    logic rst_compute=1, cancel=0, abort_commit_active=0, work_valid=0;
    wire work_ready;
    logic [31:0] work_tag=0, work_m0=0, work_n0=0;
    logic [15:0] work_m_valid=0, work_n_valid=0, work_k_total=0;
    logic s_axis_tvalid=0, s_axis_tlast=0;
    logic [63:0] s_axis_tdata=0;
    logic [7:0] s_axis_tkeep=8'hff;
    wire s_axis_tready;
    wire m_axis_tvalid, m_axis_tlast;
    wire [63:0] m_axis_tdata;
    wire [7:0] m_axis_tkeep;
    logic m_axis_tready=0, work_rsp_ready=0;
    wire work_rsp_valid, fault, quiescent;
    wire [31:0] work_rsp_tag;
    wire [$clog2(TILE_M*TILE_N*4+1)-1:0] work_rsp_bytes;
    wire [1:0] fault_class;
    int vectors, drain_cycles;

    m7_projection_work #(.OVERLAP_LOAD(1), .CONTINUOUS_K(1)) dut (
        .panel_cache_cmd(2'b0), .panel_job_gen(64'b0), .panel_block_id(8'b0),
        .panel_shape_id(8'b0), .panel_job_last(1'b0), .panel_retire_ok(1'b0),
        .panel_invalidate(1'b0), .panel_retire_tag(32'b0), .*
    );

    function automatic byte unsigned aval(input int row,k);
        return (row*11+k*3+29);
    endfunction
    function automatic byte bval(input int k,col);
        return byte'((k*17+col*11+57)&255) - 8'sd128;
    endfunction
    function automatic [31:0] reference_at(input int row,col,k_total);
        longint expected;
        expected=0;
        for (int k=0;k<k_total;k++)
            expected+=(int'(aval(row,k))-137)*int'(bval(k,col));
        return 32'(expected);
    endfunction

    always @(posedge clk_compute) begin
        if (rst_compute) begin vectors<=0; drain_cycles<=0; end
        else begin
            if (dut.mac_valid && dut.mac_ready) begin
                if (dut.mac_q != vectors) $fatal(1,"bad absolute K index %0d expected %0d",dut.mac_q,vectors);
                vectors<=vectors+1;
            end
            if (dut.compute.state==3'd2) drain_cycles<=drain_cycles+1;
        end
    end

    task automatic send(input logic [63:0] data, input bit last);
        @(negedge clk_compute);
        s_axis_tvalid=1; s_axis_tdata=data; s_axis_tlast=last;
        do @(posedge clk_compute); while (!s_axis_tready);
    endtask

    task automatic feed(input int k_total);
        logic [63:0] data;
        send(64'd137,0);
        for (int base=0;base<k_total;base+=TILE_K) begin
            for (int row=0;row<TILE_M;row++) begin
                for (int q=0;q<TILE_K;q+=8) begin
                    for (int j=0;j<8;j++) data[8*j+:8]=aval(row,base+q+j);
                    send(data,0);
                end
            end
            for (int q=0;q<TILE_K;q++) begin
                for (int col=0;col<TILE_N;col+=8) begin
                    for (int j=0;j<8;j++) data[8*j+:8]=bval(base+q,col+j);
                    send(data,base+TILE_K>=k_total && q==TILE_K-1 && col==TILE_N-8);
                end
            end
        end
        @(negedge clk_compute);
        s_axis_tvalid=0; s_axis_tlast=0;
    endtask

    task automatic receive(input int m,n,k, input bit stall);
        int words, cycles;
        logic [63:0] expected;
        logic [72:0] previous;
        bit must_hold;
        words=0; cycles=0; must_hold=0;
        while (words<m*n) begin
            @(negedge clk_compute);
            m_axis_tready=!stall || cycles%9>=4;
            work_rsp_ready=0;
            @(posedge clk_compute);
            if (must_hold && (!m_axis_tvalid || {m_axis_tdata,m_axis_tkeep,m_axis_tlast} !== previous))
                $fatal(1,"stalled output changed");
            must_hold=m_axis_tvalid && !m_axis_tready;
            previous={m_axis_tdata,m_axis_tkeep,m_axis_tlast};
            if (m_axis_tvalid&&m_axis_tready) begin
                expected[31:0]=reference_at(words/n,words%n,k);
                expected[63:32]=words+1<m*n ? reference_at((words+1)/n,(words+1)%n,k) : 0;
                if (m_axis_tdata!==expected || m_axis_tlast!==(words+2>=m*n) ||
                    m_axis_tkeep!==(words+1<m*n ? 8'hff : 8'h0f))
                    $fatal(1,"INT64 mismatch m=%0d n=%0d k=%0d word=%0d",m,n,k,words);
                words+=2;
            end
            cycles++;
        end
        @(negedge clk_compute);
        m_axis_tready=0;
        while (!work_rsp_valid) @(negedge clk_compute);
        if (work_rsp_tag!=work_tag || work_rsp_bytes!=m*n*4 || fault ||
            vectors!=k || drain_cycles!=TILE_M+TILE_N-2)
            $fatal(1,"response metadata K=%0d fires=%0d drain=%0d",k,vectors,drain_cycles);
        work_rsp_ready=1;
        @(negedge clk_compute);
        work_rsp_ready=0;
        if (!quiescent) $fatal(1,"failed to retire result bank");
        $display("PASS U5_EDGE M=%0d N=%0d K=%0d vectors=%0d drain=%0d",m,n,k,vectors,drain_cycles);
    endtask

    task automatic begin_work(input int m,n,k);
        @(negedge clk_compute);
        rst_compute=1;
        repeat (2) @(negedge clk_compute);
        rst_compute=0;
        repeat (2) @(negedge clk_compute);
        work_tag=32'(k*31); work_m_valid=16'(m); work_n_valid=16'(n); work_k_total=16'(k);
        if (!work_ready) $fatal(1,"work not ready at reset");
        work_valid=1;
        @(negedge clk_compute);
        work_valid=0;
    endtask

    task automatic run(input int m,n,k, input bit stall);
        begin_work(m,n,k);
        fork feed(k); receive(m,n,k,stall); join
    endtask

    task automatic mid_k_cancel;
        begin_work(3,5,129);
        fork : during_k
            feed(129);
            begin
                wait(vectors==17);
                @(negedge clk_compute);
                cancel=1;
                @(posedge clk_compute);
                #1;
                if (m_axis_tvalid || work_rsp_valid) $fatal(1,"cancel published partial K");
            end
        join_any
        disable during_k;
        @(negedge clk_compute);
        s_axis_tvalid=0; s_axis_tlast=0;
        repeat (6) @(negedge clk_compute);
        if (!quiescent || work_rsp_valid || m_axis_tvalid || vectors!=17)
            $fatal(1,"cancel did not discard all uncommitted K");
        cancel=0;
        $display("PASS U5_CANCEL vectors=%0d",vectors);
    endtask

    initial begin
        run(3,5,1,1);
        run(3,5,63,0);
        run(16,16,64,1);
        run(3,5,65,1);
        mid_k_cancel();
        run(3,5,4096,1);
        $finish;
    end
    initial begin #2000000; $fatal(1,"U5 work watchdog"); end
endmodule
`default_nettype wire
