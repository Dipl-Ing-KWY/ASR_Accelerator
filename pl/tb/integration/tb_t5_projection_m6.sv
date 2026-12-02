`timescale 1ns/1ps
module tb_t5_projection_m6;
    import m6_control_params_pkg::*;
    reg clk_compute=0, rst_compute=1;
    always #5 clk_compute=~clk_compute;
    wire irq;
    reg [31:0] s_axi_awaddr=0, s_axi_wdata=0, s_axi_araddr=0;
    reg [2:0] s_axi_awprot=0, s_axi_arprot=0;
    reg [3:0] s_axi_wstrb=4'hf;
    reg s_axi_awvalid=0, s_axi_wvalid=0, s_axi_bready=0, s_axi_arvalid=0, s_axi_rready=0;
    wire s_axi_awready, s_axi_wready, s_axi_bvalid, s_axi_arready, s_axi_rvalid;
    wire [1:0] s_axi_bresp, s_axi_rresp;
    wire [31:0] s_axi_rdata;
    reg [63:0] s_axis_tdata=0;
    reg [7:0] s_axis_tkeep=8'hff;
    reg s_axis_tvalid=0, s_axis_tlast=0, m_axis_tready=0;
    wire s_axis_tready, m_axis_tvalid, m_axis_tlast;
    wire [63:0] m_axis_tdata;
    wire [7:0] m_axis_tkeep;
    localparam [31:0] BASE=0;
    navigator_projection_core #(.T5_PANEL_CACHE(1'b1)) dut (.*);
    reg [63:0] packet[0:159791];
    reg [31:0] golden[0:12287];
    string filename;
    integer schedule_fd, b, w, tx_beat, packet_bytes, first_word, work_cycles, group_cycles=0;
    integer active_cycle=0, last_request_cycle=0, work_window=0, job_window=0;
    integer total_tx=0, total_rx=0;
    bit stress;
    always @(posedge clk_compute) begin
        active_cycle <= active_cycle+1;
        if (dut.work_req_valid && dut.work_req_ready)
            last_request_cycle <= active_cycle;
        if (dut.work_rsp_valid && dut.work_rsp_ready)
            work_window <= active_cycle-last_request_cycle+1;
    end


    task automatic write_reg(input [31:0] addr, data, input [1:0] expected=0);
        @(negedge clk_compute);
        s_axi_awaddr=BASE+addr; s_axi_wdata=data; s_axi_awvalid=1; s_axi_wvalid=1;
        do @(posedge clk_compute); while (!(s_axi_awready && s_axi_wready));
        @(negedge clk_compute);
        s_axi_awvalid=0; s_axi_wvalid=0;
        while (!s_axi_bvalid) @(negedge clk_compute);
        if (s_axi_bresp !== expected) $fatal(1,"AXIL write %h response %h expected %h",addr,s_axi_bresp,expected);
        s_axi_bready=1;
        @(negedge clk_compute); s_axi_bready=0;
    endtask

    task automatic check_reg(input [31:0] addr, expected, input [1:0] response=0);
        @(negedge clk_compute); s_axi_araddr=BASE+addr; s_axi_arvalid=1;
        do @(posedge clk_compute); while (!s_axi_arready);
        @(negedge clk_compute); s_axi_arvalid=0;
        while (!s_axi_rvalid) @(negedge clk_compute);
        if (s_axi_rresp !== response || s_axi_rdata !== expected)
            $fatal(1,"AXIL read %h: got %h expected %h response %h",addr,s_axi_rdata,expected,s_axi_rresp);
        s_axi_rready=1;
        @(negedge clk_compute); s_axi_rready=0;
    endtask

    task automatic reset_core;
        @(negedge clk_compute);
        rst_compute=1;
        repeat (3) @(negedge clk_compute);
        rst_compute=0;
        repeat (3) @(negedge clk_compute);
        check_reg(REG_STATUS,0);
        write_reg(REG_IRQ_ENABLE,7);
    endtask

    task automatic start_work(input integer block_id, work_id, tag, in_bytes);
        write_reg(REG_BLOCK_ID,block_id);
        write_reg(REG_SHAPE_ID,1);
        write_reg(REG_WORK_ID,work_id);
        write_reg(REG_HOST_TAG,tag);
        write_reg(REG_EXPECT_IN_BYTES,in_bytes);
        write_reg(REG_EXPECT_OUT_BYTES,1024);
        write_reg(REG_COMMAND,CMD_START);
        check_reg(REG_ACTIVE_TAG,tag);
    endtask

    task automatic send_packet(input integer offset, bytes, bit wrong_tail);
        @(negedge clk_compute);
        for (integer b=0; b<bytes; b=b+8) begin
            if (stress && (b/8)%13==4) begin
                s_axis_tvalid=0;
                repeat (2) @(negedge clk_compute);
            end
            s_axis_tvalid=1;
            s_axis_tlast=wrong_tail || b+8==bytes;
            s_axis_tdata=packet[offset+b/8];
            do @(posedge clk_compute); while (!s_axis_tready);
            @(negedge clk_compute);
        end
        s_axis_tvalid=0; s_axis_tlast=0;
    endtask

    task automatic complete_work(input integer base, in_bytes);
        integer word_index;
        logic stalled;
        logic [72:0] previous;
        word_index=0;
        stalled=0;
        while (word_index<256) begin
            m_axis_tready=!stress || (active_cycle%7<3);
            @(posedge clk_compute);
            if (irq) $fatal(1,"premature IRQ before last physical output");
            if (stalled && (!m_axis_tvalid || {m_axis_tdata,m_axis_tkeep,m_axis_tlast} !== previous))
                $fatal(1,"unstable AXIS output under backpressure");
            stalled=m_axis_tvalid && !m_axis_tready;
            previous={m_axis_tdata,m_axis_tkeep,m_axis_tlast};
            if (m_axis_tvalid && m_axis_tready) begin
                if (m_axis_tkeep!==8'hff || m_axis_tlast!==(word_index==254) ||
                    m_axis_tdata!=={golden[base+word_index+1],golden[base+word_index]})
                    $fatal(1,"AXIS output or framing at word %0d",word_index);
                word_index+=2;
            end
            @(negedge clk_compute);
        end
        m_axis_tready=0;
        while (!irq) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_DONE);
        check_reg(REG_IRQ_STATUS,IRQ_DONE);
        check_reg(REG_ERROR_CODE,ERR_NONE);
        check_reg(REG_IN_BYTES_ACCEPTED,in_bytes);
        check_reg(REG_OUT_BYTES_ACCEPTED,1024);
        @(negedge clk_compute); s_axi_araddr=BASE+REG_ELAPSED_CYCLES_LO; s_axi_arvalid=1;
        do @(posedge clk_compute); while (!s_axi_arready);
        @(negedge clk_compute); s_axi_arvalid=0;
        while (!s_axi_rvalid) @(negedge clk_compute);
        if (s_axi_rresp !== 0) $fatal(1,"M6 elapsed cycle read failed");
        work_cycles=s_axi_rdata;
        s_axi_rready=1;
        @(negedge clk_compute); s_axi_rready=0;
        write_reg(REG_IRQ_STATUS,IRQ_DONE);
        check_reg(REG_STATUS,0);
        if (irq) $fatal(1,"IRQ did not clear");
    endtask

    initial begin
        if (!$value$plusargs("packet=%s",filename)) $fatal(1,"missing packet fixture");
        $readmemh(filename,packet);
        if (!$value$plusargs("gold=%s",filename)) $fatal(1,"missing golden fixture");
        $readmemh(filename,golden);
        reset_core();
        check_reg(REG_CONFIG_ID,CONFIG_ID);
        if (CONFIG_ID != 32'hF6050301 || BUILD_ID != 32'hF6050001)
            $fatal(1,"wrong generated panel identity");
        check_reg(REG_ABI_VERSION,32'h80000002);
        check_reg(REG_BUILD_ID,32'hF6050001);
        check_reg(REG_CONFIG_ID,32'hF6050301);
        if (!$value$plusargs("schedule=%s",filename)) $fatal(1,"missing schedule");
        schedule_fd=$fopen(filename,"r");
        if (!schedule_fd) $fatal(1,"could not open schedule");
        stress=$test$plusargs("STRESS");

        if ($test$plusargs("EDGE_ONLY")) begin
            write_reg(REG_JOB_GEN_LO,97);
            write_reg(REG_JOB_GEN_HI,5);
            start_work(1,1,600,38920);
            while (!irq) @(negedge clk_compute);
            check_reg(REG_ERROR_CODE,ERR_M7_INPUT);
            check_reg(REG_IN_BYTES_ACCEPTED,0);
            check_reg(REG_OUT_BYTES_ACCEPTED,0);
            reset_core();

            write_reg(REG_JOB_GEN_LO,97);
            write_reg(REG_JOB_GEN_HI,6);
            start_work(1,0,601,77832);
            send_packet(0,77832,0);
            complete_work(0,77832);
            start_work(1,1,602,38920);
            @(negedge clk_compute);
            s_axis_tdata={56'b0, (packet[9729][7:0] ^ 8'h1)};
            s_axis_tvalid=1;
            s_axis_tlast=0;
            do @(posedge clk_compute); while (!s_axis_tready);
            @(negedge clk_compute);
            s_axis_tvalid=0;
            while (!irq) @(negedge clk_compute);
            check_reg(REG_ERROR_CODE,ERR_M7_INPUT);
            check_reg(REG_IN_BYTES_ACCEPTED,8);
            check_reg(REG_OUT_BYTES_ACCEPTED,0);
            reset_core();

            write_reg(REG_JOB_GEN_LO,97);
            write_reg(REG_JOB_GEN_HI,7);
            start_work(1,0,603,77832);
            send_packet(0,77832,0);
            complete_work(0,77832);
            start_work(1,1,604,38920);
            send_packet(9729,38920,0);
            complete_work(256,38920);
            $display("PASS T5_EDGE cold HIT, wrong Za counts PARAM only, same-low fresh generation rebuild");
            $finish;
        end
        for (integer index=0; index<48; index++) begin
            if ($fscanf(schedule_fd,"%d %d %d %d %d",b,w,tx_beat,packet_bytes,first_word)!=5)
                $fatal(1,"invalid schedule at work %0d",index);
            if (w==0) begin
                write_reg(REG_COMMAND,CMD_START,2); // no committed generation after reset or job retirement
                write_reg(REG_JOB_GEN_LO,16);
                write_reg(REG_COMMAND,CMD_START,2); // avoid START with half a generation
                write_reg(REG_JOB_GEN_HI,b);
                check_reg(REG_JOB_GEN_LO,16);
                check_reg(REG_JOB_GEN_HI,b);
            end
            start_work(b,w,700+index,packet_bytes);
            send_packet(tx_beat,packet_bytes,0);
            complete_work(first_word,packet_bytes);
            total_tx+=packet_bytes;
            total_rx+=1024;
            group_cycles+=work_cycles;
            job_window+=work_window;
            $display("PASS T5_WORK index=%0d block=%0d work=%0d tx=%0d rx=1024 m6=%0d req_rsp=%0d",
                     index,b,w,packet_bytes,work_cycles,work_window);
        end
        if (total_tx!=1278336 ||total_rx!=49152) $fatal(1,"T5 total length mismatch");
        $display("PASS T5_COMPLETE works=48 tx=%0d rx=%0d m6=%0d req_rsp=%0d",
                 total_tx,total_rx,group_cycles,job_window);
        $finish;
    end

    initial begin
        repeat (1200000) @(posedge clk_compute);
        $fatal(1,"T5 full M6 watchdog");
    end
endmodule
