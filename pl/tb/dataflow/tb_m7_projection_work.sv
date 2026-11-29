`timescale 1ns/1ps
module tb_m7_projection_work #(parameter OVERLAP_LOAD=0);
    logic clk_compute=0;
    always #5 clk_compute=~clk_compute;
    logic rst_compute=1, cancel=0, work_valid=0;
    wire work_ready;
    logic [31:0] work_tag=0, work_m0=0, work_n0=0;
    logic [15:0] work_m_valid=0, work_n_valid=0, work_k_total=0;
    logic s_axis_tvalid=0, s_axis_tlast=0;
    logic [63:0] s_axis_tdata=0;
    logic [7:0] s_axis_tkeep=8'hff;
    wire s_axis_tready;
    wire m_axis_tvalid, m_axis_tlast;
    logic m_axis_tready=0;
    wire [63:0] m_axis_tdata;
    wire [7:0] m_axis_tkeep;
    wire work_rsp_valid, fault, quiescent;
    wire [1:0] fault_class;
    logic work_rsp_ready=0;
    wire [31:0] work_rsp_tag;
    wire [8:0] work_rsp_bytes;
    m7_projection_work #(.OVERLAP_LOAD(OVERLAP_LOAD)) dut (.abort_commit_active(1'b0),
        .panel_cache_cmd(2'b0), .panel_job_gen(64'b0), .panel_block_id(8'b0), .panel_shape_id(8'b0),
        .panel_job_last(1'b0), .panel_retire_ok(1'b0), .panel_invalidate(1'b0), .panel_retire_tag(32'b0), .*);

    logic [7:0] packet[0:119863];
    logic [31:0] golden[0:223];
    string filename;
    integer received, expected, gold_base, cycles=0;
    integer input_beats, mac_beats, overlap_beats;
    bit checking=0, stalled=0, steady_tx=0;
    logic [72:0] held;
    wire [72:0] axis_payload = {m_axis_tdata,m_axis_tkeep,m_axis_tlast};

    always @(posedge clk_compute) begin
        cycles=cycles+1;
        if (rst_compute) stalled=0;
        else begin
            if (checking) begin
                if (s_axis_tvalid && s_axis_tready) input_beats=input_beats+1;
                if (dut.mac_valid && dut.mac_ready) mac_beats=mac_beats+1;
                if (s_axis_tvalid && s_axis_tready && dut.mac_valid && dut.mac_ready)
                    overlap_beats=overlap_beats+1;
            end
            if (stalled && (!m_axis_tvalid || axis_payload !== held))
                $fatal(1,"AXIS beat changed across stall or cancel");
            stalled=m_axis_tvalid && !m_axis_tready;
            held=axis_payload;
            if (checking && (fault || work_rsp_valid && received != expected))
                $fatal(1,"unexpected fault or premature work response");
            if (checking && m_axis_tvalid && m_axis_tready) begin
                if (received >= expected || m_axis_tdata[31:0] !== golden[gold_base+received])
                    $fatal(1,"low word mismatch tag=%h word=%0d",work_tag,received);
                if (received+1 == expected) begin
                    if (m_axis_tdata[63:32] !== 32'b0 || m_axis_tkeep !== 8'h0f || !m_axis_tlast)
                        $fatal(1,"odd final beat mismatch");
                    received=received+1;
                end else begin
                    if (m_axis_tdata[63:32] !== golden[gold_base+received+1] ||
                        m_axis_tkeep !== 8'hff || m_axis_tlast !== (received+2 == expected))
                        $fatal(1,"packed beat mismatch tag=%h word=%0d",work_tag,received);
                    received=received+2;
                end
            end
        end
    end

    task automatic reset_local;
        @(negedge clk_compute);
        checking=0; rst_compute=1; cancel=0; work_valid=0; s_axis_tvalid=0;
        m_axis_tready=0; work_rsp_ready=0;
        repeat (3) @(negedge clk_compute);
        rst_compute=0;
        repeat (2) @(negedge clk_compute);
        if (!quiescent || fault) $fatal(1,"reset did not restore quiescence");
    endtask

    task automatic descriptor(input integer tag, rows, cols, k, m0, n0);
        work_tag=tag; work_m_valid=rows; work_n_valid=cols; work_k_total=k;
        work_m0=m0; work_n0=n0; work_valid=1;
        do @(posedge clk_compute); while (!work_ready);
        @(negedge clk_compute); work_valid=0;
    endtask

    task automatic send_packet(input integer offset, nbytes);
        for (integer b=0; b<nbytes; b=b+8) begin
            s_axis_tvalid=1; s_axis_tlast=(b+8==nbytes);
            for (integer lane=0; lane<8; lane=lane+1)
                s_axis_tdata[lane*8+:8]=packet[offset+b+lane];
            do @(posedge clk_compute); while (!s_axis_tready);
            @(negedge clk_compute);
        end
        s_axis_tvalid=0; s_axis_tlast=0;
    endtask

    task automatic replay(input integer tag, offset, nbytes, rows, cols, k, base, m0, n0);
        integer start_cycle;
        received=0; expected=rows*cols; gold_base=base; checking=1;
        input_beats=0; mac_beats=0; overlap_beats=0;
        start_cycle=cycles;
        descriptor(tag,rows,cols,k,m0,n0);
        send_packet(offset,nbytes);
        while (!work_rsp_valid) begin
            m_axis_tready=steady_tx || ((cycles%7<3) && !(m_axis_tlast && cycles%13<8));
            @(negedge clk_compute);
        end
        m_axis_tready=0;
        repeat (5) begin
            if (!work_rsp_valid || work_rsp_tag !== tag || work_rsp_bytes !== expected*4 || work_ready)
                $fatal(1,"invalid response under backpressure");
            @(negedge clk_compute);
        end
        work_rsp_ready=1;
        @(negedge clk_compute);
        work_rsp_ready=0;
        if (!quiescent) $fatal(1,"work did not release all leaf state");
        checking=0;
        if (input_beats!=nbytes/8 || mac_beats!=k || (OVERLAP_LOAD && k>64 && !overlap_beats) ||
            (!OVERLAP_LOAD && overlap_beats)) $fatal(1,"unexpected input, MAC or overlap count");
        $display("PASS tag=%0d K=%0d output_bytes=%0d cycles=%0d input_beats=%0d mac_beats=%0d overlap=%0d",
                 tag,k,expected*4,cycles-start_cycle,input_beats,mac_beats,overlap_beats);
    endtask

    initial begin
        steady_tx=$test$plusargs("steady_tx");
        if (!$value$plusargs("packet=%s",filename)) $fatal(1,"missing packet fixture");
        $readmemh(filename,packet);
        if (!$value$plusargs("gold=%s",filename)) $fatal(1,"missing golden fixture");
        $readmemh(filename,golden);
        reset_local();
        replay(1,0,38920,8,8,2432,0,0,0);
        replay(2,38920,10248,8,8,640,64,0,0);
        replay(3,49168,2056,1,2,65,128,8,8);
        replay(4,51224,1032,3,5,1,130,0,0);
        replay(5,52256,1032,7,1,63,145,0,0);
        replay(6,53288,1032,2,8,64,152,0,0);
        replay(7,54320,65544,8,7,4096,168,0,0);

        descriptor(8,3,5,1,0,0);
        send_packet(51224,1032);
        while (!m_axis_tvalid) @(negedge clk_compute);
        cancel=1;
        repeat (5) @(negedge clk_compute);
        if (work_rsp_valid || quiescent || work_ready) $fatal(1,"cancel mishandled stalled beat");
        m_axis_tready=1;
        repeat (5) @(negedge clk_compute);
        if (m_axis_tvalid || work_rsp_valid || !quiescent || work_ready || work_rsp_bytes != 8)
            $fatal(1,"abort did not drain exactly one committed beat");
        reset_local();
        descriptor(9,8,8,640,0,0);
        s_axis_tvalid=1; s_axis_tlast=1;
        @(negedge clk_compute); s_axis_tvalid=0;
        repeat (4) @(negedge clk_compute);
        if (!fault || !quiescent || work_ready || work_rsp_valid || m_axis_tvalid)
            $fatal(1,"malformed packet escaped fault barrier");
        reset_local();
        replay(10,51224,1032,3,5,1,130,0,0);
        $display("PASS M7 projection work");
        $finish;
    end

    initial begin
        repeat (100000) @(posedge clk_compute);
        $fatal(1,"watchdog tag=%h fault=%b compute=%0d final=%b received=%b committed=%b tx=%0d bytes=%0d",
               work_tag,fault,dut.compute.state,dut.final_slice,
               dut.all_results_received,dut.all_results_ready,dut.packer.state_q,work_rsp_bytes);
    end
endmodule
