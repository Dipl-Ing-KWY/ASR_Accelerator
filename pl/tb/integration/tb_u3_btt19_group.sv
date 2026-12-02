`timescale 1ns/1ps
module tb_u3_btt19_group #(parameter bit CONTINUOUS_K = 1'b0);
    reg clk_compute = 0;
    reg rst_compute = 1;
    always #5 clk_compute = ~clk_compute;

    reg [31:0] s_axi_awaddr = 0, s_axi_wdata = 0, s_axi_araddr = 0;
    reg [2:0] s_axi_awprot = 0, s_axi_arprot = 0;
    reg [3:0] s_axi_wstrb = 4'hf;
    reg s_axi_awvalid = 0, s_axi_wvalid = 0, s_axi_bready = 0;
    reg s_axi_arvalid = 0, s_axi_rready = 0;
    wire s_axi_awready, s_axi_wready, s_axi_bvalid, s_axi_arready, s_axi_rvalid;
    wire [1:0] s_axi_bresp, s_axi_rresp;
    wire [31:0] s_axi_rdata;
    reg [63:0] s_axis_tdata = 0;
    reg [7:0] s_axis_tkeep = 8'hff;
    reg s_axis_tlast = 0, s_axis_tvalid = 0, m_axis_tready = 0;
    wire s_axis_tready, m_axis_tvalid, m_axis_tlast;
    wire [63:0] m_axis_tdata;
    wire [7:0] m_axis_tkeep;
    wire irq;

    localparam [31:0] REG_IP_ID=32'h00, REG_ABI=32'h04, REG_BUILD=32'h08,
        REG_CONFIG=32'h0c, REG_COMMAND=32'h10, REG_STATUS=32'h14,
        REG_IRQ_STATUS=32'h18, REG_IRQ_ENABLE=32'h1c, REG_BLOCK=32'h20,
        REG_SHAPE=32'h24, REG_SELECTOR=32'h28, REG_HOST_TAG=32'h2c,
        REG_EXPECT_IN=32'h30, REG_EXPECT_OUT=32'h34, REG_ACTIVE_TAG=32'h38,
        REG_IN_BYTES=32'h3c, REG_OUT_BYTES=32'h40, REG_ERROR=32'h44,
        REG_CYCLES_LO=32'h48, REG_CYCLES_HI=32'h4c,
        REG_JOB_GEN_LO=32'h50, REG_JOB_GEN_HI=32'h54;
    localparam [31:0] CMD_START=1, CMD_ABORT=2;
    localparam [31:0] STATUS_DONE=2, STATUS_ERROR=4, STATUS_ABORTED=8;
    localparam [31:0] IRQ_DONE=1, IRQ_ERROR=2, IRQ_ABORTED=4;
    localparam [31:0] ERR_NONE=0, ERR_M7_INPUT=32'h100;
    localparam integer TX_BYTES [0:3] = '{505952, 505952, 133216, 133216};
    localparam integer RX_BYTES = 12288;
    localparam [31:0] SELECTORS [0:3] = '{32'h80000010,32'h80000011,32'h80000012,32'h80000013};
    localparam [31:0] TAG_BASE [0:3] = '{32'h00001000,32'h0000100c,32'h00002000,32'h0000200c};
    localparam [31:0] GEN_LO [0:3] = '{32'h00001234,32'h00001234,32'h00005678,32'h00005678};
    localparam [31:0] GEN_HI [0:3] = '{32'h00000001,32'h00000001,32'h00000002,32'h00000002};

    navigator_u3_btt19_group_trial #(.CONTINUOUS_K(CONTINUOUS_K)) dut (
        .clk_compute(clk_compute), .rst_compute(rst_compute),
        .s_axi_awaddr(s_axi_awaddr), .s_axi_awprot(s_axi_awprot), .s_axi_awvalid(s_axi_awvalid), .s_axi_awready(s_axi_awready),
        .s_axi_wdata(s_axi_wdata), .s_axi_wstrb(s_axi_wstrb), .s_axi_wvalid(s_axi_wvalid), .s_axi_wready(s_axi_wready),
        .s_axi_bresp(s_axi_bresp), .s_axi_bvalid(s_axi_bvalid), .s_axi_bready(s_axi_bready),
        .s_axi_araddr(s_axi_araddr), .s_axi_arprot(s_axi_arprot), .s_axi_arvalid(s_axi_arvalid), .s_axi_arready(s_axi_arready),
        .s_axi_rdata(s_axi_rdata), .s_axi_rresp(s_axi_rresp), .s_axi_rvalid(s_axi_rvalid), .s_axi_rready(s_axi_rready),
        .s_axis_tdata(s_axis_tdata), .s_axis_tkeep(s_axis_tkeep), .s_axis_tlast(s_axis_tlast), .s_axis_tvalid(s_axis_tvalid), .s_axis_tready(s_axis_tready),
        .m_axis_tdata(m_axis_tdata), .m_axis_tkeep(m_axis_tkeep), .m_axis_tlast(m_axis_tlast), .m_axis_tvalid(m_axis_tvalid), .m_axis_tready(m_axis_tready),
        .irq(irq)
    );

    reg [63:0] packet [0:159791];
    reg [31:0] golden [0:12287];
    string filename;
    integer tx_word_offset [0:3] = '{0,63244,126488,143140};
    integer golden_word_offset [0:3] = '{0,3072,6144,9216};
    integer total_tx=0, total_rx=0, done_count=0;
    integer active_group=-1;
    bit measure_positive, no_test_stalls;
    integer busy_cycles [0:3] = '{0,0,0,0};
    integer mac_fire [0:3] = '{0,0,0,0};
    integer mac_wait [0:3] = '{0,0,0,0};
    integer drain_cycles [0:3] = '{0,0,0,0};
    integer tiles [0:3] = '{0,0,0,0};
    integer output_stalls [0:3] = '{0,0,0,0};
    integer output_gaps [0:3] = '{0,0,0,0};
    wire compute_ready = dut.group_trial.work_leaf.mac_ready;
    wire operand_valid = dut.group_trial.work_leaf.mac_valid;
    wire [15:0] accepted = dut.group_trial.work_leaf.compute.accepted_count;
    wire [15:0] committed = dut.group_trial.work_leaf.compute.committed_count;

    // Drain is the post-accept interval with uncommitted MACs. Measured event
    // counts can overlap (e.g. output ready gaps and compute) and are not summed.
    always @(posedge clk_compute) begin
        if (measure_positive && dut.control.busy) begin
            busy_cycles[active_group]++;
            if (compute_ready && operand_valid) mac_fire[active_group]++;
            if (compute_ready && !operand_valid) mac_wait[active_group]++;
            if (!compute_ready && accepted != committed) drain_cycles[active_group]++;
            if (dut.group_trial.local_retire) tiles[active_group]++;
            if (m_axis_tvalid && !m_axis_tready) output_stalls[active_group]++;
            if (!m_axis_tvalid && m_axis_tready) output_gaps[active_group]++;
        end
    end


    task automatic write_reg(input [31:0] addr, data, input [1:0] expected=0);
        bit aw_done, w_done;
        begin
        aw_done=0; w_done=0;
        @(negedge clk_compute);
        s_axi_awaddr=addr; s_axi_wdata=data; s_axi_awvalid=1; s_axi_wvalid=1;
        while (!aw_done || !w_done) begin
            @(posedge clk_compute);
            if (!aw_done && s_axi_awready) aw_done=1;
            if (!w_done && s_axi_wready) w_done=1;
            @(negedge clk_compute);
            if (aw_done) s_axi_awvalid=0;
            if (w_done) s_axi_wvalid=0;
        end
        while (!s_axi_bvalid) @(negedge clk_compute);
        if (s_axi_bresp !== expected) $fatal(1,"AXIL write %h response %h expected %h",addr,s_axi_bresp,expected);
        s_axi_bready=1; @(negedge clk_compute); s_axi_bready=0;
        end
    endtask

    task automatic read_reg(input [31:0] addr, output [31:0] value);
        @(negedge clk_compute); s_axi_araddr=addr; s_axi_arvalid=1;
        do @(posedge clk_compute); while (!s_axi_arready);
        @(negedge clk_compute); s_axi_arvalid=0;
        while (!s_axi_rvalid) @(negedge clk_compute);
        if (s_axi_rresp !== 0) $fatal(1,"AXIL read %h response %h",addr,s_axi_rresp);
        value=s_axi_rdata; s_axi_rready=1; @(negedge clk_compute); s_axi_rready=0;
    endtask

    task automatic check_reg(input [31:0] addr, expected);
        reg [31:0] value;
        begin read_reg(addr,value); if (value !== expected) $fatal(1,"register %h got %h expected %h",addr,value,expected); end
    endtask

    task automatic wait_terminal_status(input [31:0] expected);
        reg [31:0] value;
        integer timeout;
        begin
            timeout=0; value=32'h1;
            while (value[0] && timeout<10000) begin
                read_reg(REG_STATUS,value);
                if (value[0]) begin repeat (4) @(posedge clk_compute); timeout=timeout+1; end
            end
            if (value !== expected) $fatal(1,"terminal status got %h expected %h",value,expected);
        end
    endtask

    task automatic reset_core;
        @(negedge clk_compute); rst_compute=1;
        s_axis_tvalid=0; s_axis_tlast=0; s_axis_tkeep=8'hff; m_axis_tready=0;
        repeat (4) @(negedge clk_compute);
        rst_compute=0; repeat (4) @(negedge clk_compute);
        check_reg(REG_STATUS,0); write_reg(REG_IRQ_ENABLE,7);
    endtask

    task automatic start_group(input integer index, input [31:0] generation_low, generation_high);
        active_group=index;
        write_reg(REG_JOB_GEN_LO,generation_low);
        write_reg(REG_JOB_GEN_HI,generation_high);
        write_reg(REG_BLOCK,index < 2 ? 1 : 2);
        write_reg(REG_SHAPE,1);
        write_reg(REG_SELECTOR,SELECTORS[index]);
        write_reg(REG_HOST_TAG,TAG_BASE[index]);
        write_reg(REG_EXPECT_IN,TX_BYTES[index]);
        write_reg(REG_EXPECT_OUT,RX_BYTES);
        write_reg(REG_COMMAND,CMD_START);
        check_reg(REG_ACTIVE_TAG,TAG_BASE[index]);
    endtask

    task automatic send_group(input integer index);
        integer n, base, accepted;
        begin
            base=tx_word_offset[index]; accepted=0;
            @(negedge clk_compute);
            for (n=0; n<TX_BYTES[index]/8; n=n+1) begin
                if (!no_test_stalls && (n % 97)==31) begin s_axis_tvalid=0; repeat (1) @(negedge clk_compute); end
                s_axis_tdata=packet[base+n];
                s_axis_tkeep=8'hff;
                s_axis_tlast=(n==TX_BYTES[index]/8-1);
                s_axis_tvalid=1;
                do @(posedge clk_compute); while (!s_axis_tready);
                if (s_axis_tdata !== packet[base+n] || s_axis_tkeep !== 8'hff ||
                    s_axis_tlast !== (n==TX_BYTES[index]/8-1))
                    $fatal(1,"group %0d TX beat %0d changed before accepted handshake",index,n);
                accepted=accepted+1;
                @(negedge clk_compute);
            end
            s_axis_tvalid=0; s_axis_tlast=0; s_axis_tkeep=8'hff;
            if (accepted!=TX_BYTES[index]/8) $fatal(1,"group %0d accepted TX beat count=%0d",index,accepted);
        end
    endtask

    task automatic receive_group(input integer index);
        integer n, base, ready_cycle;
        reg [63:0] expected_data;
        reg stalled;
        reg [72:0] held;
        begin
            base=golden_word_offset[index]; n=0; stalled=0; held=0; ready_cycle=0;
            while (n<RX_BYTES/8) begin
                @(negedge clk_compute); m_axis_tready=no_test_stalls || (ready_cycle%11<7); ready_cycle=ready_cycle+1;
                @(posedge clk_compute);
                if (irq && n<RX_BYTES/8) $fatal(1,"group %0d terminal IRQ before final external output beat",index);
                if (stalled && (!m_axis_tvalid || {m_axis_tdata,m_axis_tkeep,m_axis_tlast} !== held))
                    $fatal(1,"group %0d output changed under stall at beat %0d",index,n);
                stalled=m_axis_tvalid && !m_axis_tready;
                held={m_axis_tdata,m_axis_tkeep,m_axis_tlast};
                if (m_axis_tvalid && m_axis_tready) begin
                    expected_data={golden[base+2*n+1],golden[base+2*n]};
                    if (m_axis_tkeep!==8'hff || m_axis_tlast!==(n==RX_BYTES/8-1) || m_axis_tdata!==expected_data)
                        $fatal(1,"group %0d output mismatch beat %0d got=%h keep=%h last=%b expected=%h",index,n,m_axis_tdata,m_axis_tkeep,m_axis_tlast,expected_data);
                    n=n+1;
                end
            end
            @(negedge clk_compute); m_axis_tready=0;
        end
    endtask

    task automatic wait_done(input integer index);
        reg [31:0] cycle_lo, cycle_hi;
        integer timeout;
        begin
            timeout=0;
            while (!irq && timeout<2000000) begin @(negedge clk_compute); timeout=timeout+1; end
            if (!irq) $fatal(1,"group %0d completion watchdog",index);
            check_reg(REG_STATUS,STATUS_DONE); check_reg(REG_IRQ_STATUS,IRQ_DONE);
            check_reg(REG_ERROR,ERR_NONE); check_reg(REG_ACTIVE_TAG,TAG_BASE[index]);
            check_reg(REG_IN_BYTES,TX_BYTES[index]); check_reg(REG_OUT_BYTES,RX_BYTES);
            read_reg(REG_CYCLES_LO,cycle_lo); read_reg(REG_CYCLES_HI,cycle_hi);
            if ({cycle_hi,cycle_lo} !== 64'(busy_cycles[index]) ||
                tiles[index] != 12 || mac_fire[index] != 12*(index < 2 ? 2432 : 640))
                $fatal(1,"BTT19 performance monitor identity or work count mismatch for group %0d",index);
            $display("V05_05_U3 group=%0d continuous=%0d m6=%0d tiles=%0d mac=%0d mac_wait=%0d drain=%0d output_stall=%0d output_gap=%0d",
                     index,CONTINUOUS_K,{cycle_hi,cycle_lo},tiles[index],mac_fire[index],mac_wait[index],
                     drain_cycles[index],output_stalls[index],output_gaps[index]);
            write_reg(REG_IRQ_STATUS,IRQ_DONE); check_reg(REG_STATUS,0);
            if (irq) $fatal(1,"group %0d DONE irq did not clear",index);
            total_tx=total_tx+TX_BYTES[index]; total_rx=total_rx+RX_BYTES; done_count=done_count+1;
            $display("PASS BTT19_GROUP index=%0d selector=%h tx=%0d rx=%0d done=1",index,SELECTORS[index],TX_BYTES[index],RX_BYTES);
        end
    endtask

    task automatic run_positive(input integer index);
        begin
            measure_positive=1;
            start_group(index,GEN_LO[index],GEN_HI[index]);
            fork
                send_group(index);
                receive_group(index);
            join
            wait_done(index);
            measure_positive=0;
        end
    endtask

    task automatic run_bad_keep;
        begin
            start_group(0,32'h00009999,32'h00000003);
            @(negedge clk_compute); s_axis_tdata=packet[0]; s_axis_tkeep=8'h7f; s_axis_tlast=0; s_axis_tvalid=1;
            do @(posedge clk_compute); while (!s_axis_tready);
            @(negedge clk_compute); s_axis_tvalid=0; s_axis_tkeep=8'hff;
            wait (irq);
            wait_terminal_status(STATUS_ERROR);
            check_reg(REG_STATUS,STATUS_ERROR); check_reg(REG_IRQ_STATUS,IRQ_ERROR); check_reg(REG_ERROR,ERR_M7_INPUT);
            if (m_axis_tvalid) $fatal(1,"bad first TKEEP produced output");
            write_reg(REG_IRQ_STATUS,IRQ_ERROR);
            $display("PASS BTT19_NEG bad first TKEEP rejected without output publication");
        end
    endtask

    task automatic run_extra_tail_at_response;
        integer timeout;
        bit pending_response;
        begin
            start_group(0,32'h0000bbbb,32'h00000005);
            fork
                send_group(0);
                receive_group(0);
            join
            timeout=0;
            while (!dut.work_rsp_valid && timeout<10000) begin @(negedge clk_compute); timeout=timeout+1; end
            if (!dut.work_rsp_valid || !dut.work_rsp_ready)
                $fatal(1,"extra-tail case failed to reach pending group response");
            pending_response=dut.work_rsp_valid && dut.work_rsp_ready;
            s_axis_tdata=64'hdecafbaddecafbad; s_axis_tkeep=8'hff; s_axis_tlast=0; s_axis_tvalid=1;
            #1;
            if (!pending_response || dut.work_rsp_valid || !s_axis_tready)
                $fatal(1,"extra-tail injection did not overlap pending response/input ready");
            @(posedge clk_compute);
            if (!s_axis_tready) $fatal(1,"extra-tail beat did not handshake at response boundary");
            @(negedge clk_compute); s_axis_tvalid=0; s_axis_tlast=0;
            timeout=0;
            while (!irq && timeout<10000) begin @(negedge clk_compute); timeout=timeout+1; end
            if (!irq) $fatal(1,"extra-tail protocol error did not interrupt pending response");
            wait_terminal_status(STATUS_ERROR);
            check_reg(REG_IRQ_STATUS,IRQ_ERROR); check_reg(REG_ERROR,ERR_M7_INPUT);
            if (m_axis_tvalid) $fatal(1,"extra-tail protocol error left an output beat");
            $display("PASS BTT19_NEG post-TLAST extra beat suppresses pending DONE");
        end
    endtask

    task automatic run_cancel_stalled_output;
        reg [72:0] held;
        integer timeout, drained, idle_count;
        begin
            start_group(0,32'h0000aaaa,32'h00000004);
            fork : cancel_case
                send_group(0);
                begin
                    timeout=0;
                    while (!m_axis_tvalid && timeout<1000000) begin @(negedge clk_compute); timeout=timeout+1; end
                    if (!m_axis_tvalid) $fatal(1,"cancel case produced no stalled output to check");
                    m_axis_tready=0; held={m_axis_tdata,m_axis_tkeep,m_axis_tlast};
                    repeat (4) begin
                        @(posedge clk_compute);
                        if (!m_axis_tvalid || {m_axis_tdata,m_axis_tkeep,m_axis_tlast} !== held)
                            $fatal(1,"cancel case output changed before abort");
                    end
                    write_reg(REG_COMMAND,CMD_ABORT);
                    repeat (2) begin
                        @(posedge clk_compute);
                        if (!m_axis_tvalid || {m_axis_tdata,m_axis_tkeep,m_axis_tlast} !== held)
                            $fatal(1,"cancel withdrew committed external beat");
                    end
                    @(negedge clk_compute); m_axis_tready=1;
                    @(posedge clk_compute);
                    if (!m_axis_tvalid || {m_axis_tdata,m_axis_tkeep,m_axis_tlast} !== held)
                        $fatal(1,"cancelled output beat was not held through its handshake");
                    drained=1; idle_count=0; timeout=0;
                    while (idle_count<4 && timeout<2048) begin
                        @(posedge clk_compute); timeout=timeout+1;
                        if (m_axis_tvalid && m_axis_tready) begin drained=drained+1; idle_count=0; end
                        else if (!m_axis_tvalid) idle_count=idle_count+1;
                        @(negedge clk_compute);
                    end
                    if (timeout>=2048 || drained>128) $fatal(1,"cancel output drain did not quiesce beats=%0d",drained);
                    m_axis_tready=0;
                    timeout=0;
                    while (!irq && timeout<200000) begin @(negedge clk_compute); timeout=timeout+1; end
                    if (!irq) $fatal(1,"cancel terminal watchdog");
                    wait_terminal_status(STATUS_ABORTED);
                    check_reg(REG_STATUS,STATUS_ABORTED); check_reg(REG_IRQ_STATUS,IRQ_ABORTED);
                    check_reg(REG_ERROR,ERR_NONE);
                    if (m_axis_tvalid) $fatal(1,"new output remained after cancelled beat drained");
                    write_reg(REG_IRQ_STATUS,IRQ_ABORTED);
                    $display("PASS BTT19_NEG cancel preserves stalled beat, aborts without DONE");
                end
            join
        end
    endtask

    initial begin
        no_test_stalls=$test$plusargs("NO_TEST_STALLS");
        if (!$value$plusargs("packet=%s",filename)) filename="packet.hex";
        $readmemh(filename,packet);
        if (!$value$plusargs("gold=%s",filename)) filename="golden.hex";
        $readmemh(filename,golden);
        reset_core();
        check_reg(REG_IP_ID,32'h4d365359); check_reg(REG_ABI,32'h80000004);
        check_reg(REG_BUILD,32'hf6060002); check_reg(REG_CONFIG,32'hf6060401);
        run_positive(0); run_positive(1); run_positive(2); run_positive(3);
        if (total_tx!=1278336 || total_rx!=49152 || done_count!=4)
            $fatal(1,"four-group aggregate mismatch tx=%0d rx=%0d done=%0d",total_tx,total_rx,done_count);
        $display("PASS BTT19_COMPLETE groups=4 works=48 tx=%0d rx=%0d DONE=%0d",total_tx,total_rx,done_count);
        reset_core(); run_bad_keep();
        reset_core(); run_extra_tail_at_response();
        reset_core(); run_cancel_stalled_output();
        $display("PASS BTT19_NEGATIVE bad_keep post_tlast cancel");
        $finish;
    end

    initial begin
        repeat (4000000) @(posedge clk_compute);
        $fatal(1,"BTT19 full-group watchdog");
    end
endmodule

module tb_u3_btt19_group_continuous;
    tb_u3_btt19_group #(.CONTINUOUS_K(1'b1)) test();
endmodule
