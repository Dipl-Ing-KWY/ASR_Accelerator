`timescale 1ns/1ps
module tb_t3_work_replay #(parameter OVERLAP_LOAD=0);
    logic clk_compute=0;
    always #5 clk_compute=~clk_compute;
    logic rst_compute=1, cancel=0, abort_commit_active=0, work_valid=0;
    wire work_ready;
    logic [31:0] work_tag, work_m0, work_n0;
    logic [15:0] work_m_valid=16, work_n_valid=16, work_k_total;
    logic s_axis_tvalid=0, s_axis_tlast=0;
    logic [63:0] s_axis_tdata=0;
    logic [7:0] s_axis_tkeep='1;
    wire s_axis_tready, m_axis_tvalid, m_axis_tlast;
    logic m_axis_tready=0;
    wire [63:0] m_axis_tdata;
    wire [7:0] m_axis_tkeep;
    wire work_rsp_valid, fault, quiescent;
    wire [1:0] fault_class;
    logic work_rsp_ready=0;
    wire [31:0] work_rsp_tag;
    wire [10:0] work_rsp_bytes;
    m7_projection_work #(.OVERLAP_LOAD(OVERLAP_LOAD)) dut (.panel_cache_cmd(2'b0), .panel_job_gen(64'b0), .panel_block_id(8'b0), .panel_shape_id(8'b0),
        .panel_job_last(1'b0), .panel_retire_ok(1'b0), .panel_invalidate(1'b0), .panel_retire_tag(32'b0), .*);

    logic [63:0] packet[0:294959];
    logic [31:0] golden[0:12287];
    string path;
    integer cycle=0, received, gold_base, input_beats, mac_beats, overlap_beats;
    integer src_stall, src_empty, dst_stall, output_beats, result_fire;
    integer total_cycles=0, total_overlap=0;
    bit active=0, held_valid=0, stress=0, sending_done=0;
    logic [72:0] held;
    wire [72:0] output_payload={m_axis_tdata,m_axis_tkeep,m_axis_tlast};

    always @(posedge clk_compute) begin
        cycle=cycle+1;
        if (active) begin
            if (fault || (work_rsp_valid && received!=256))
                $fatal(1,"early response or fault on tag %d",work_tag);
            input_beats += int'(s_axis_tvalid && s_axis_tready);
            src_stall += int'(s_axis_tvalid && !s_axis_tready);
            src_empty += int'(!s_axis_tvalid && s_axis_tready);
            dst_stall += int'(m_axis_tvalid && !m_axis_tready);
            mac_beats += int'(dut.mac_valid && dut.mac_ready);
            overlap_beats += int'(dut.mac_valid && dut.mac_ready && s_axis_tvalid && s_axis_tready);
            result_fire += int'(dut.result_valid && dut.result_ready);
            if (held_valid && (!m_axis_tvalid || output_payload !== held))
                $fatal(1,"output changed under stall");
            held_valid=m_axis_tvalid && !m_axis_tready;
            held=output_payload;
            if (m_axis_tvalid && m_axis_tready) begin
                if (received>=256 || m_axis_tdata !== {golden[gold_base+received+1],golden[gold_base+received]})
                    $fatal(1,"output sample mismatch tag=%d index=%d",work_tag,received);
                if (m_axis_tkeep!==8'hff || m_axis_tlast!==(received==254))
                    $fatal(1,"output framing mismatch");
                received+=2;
                output_beats+=1;
            end
        end else held_valid=0;
    end

    task automatic send_packet(input integer first, length);
        for(integer i=0;i<length;i=i+1) begin
            if(stress && i%13==4) begin
                s_axis_tvalid=0;
                repeat(2) @(negedge clk_compute);
            end
            s_axis_tdata=packet[first+i];
            s_axis_tlast=(i+1==length);
            s_axis_tvalid=1;
            do @(posedge clk_compute); while(!s_axis_tready);
            @(negedge clk_compute);
        end
        s_axis_tvalid=0;
        s_axis_tlast=0;
        sending_done=1;
    endtask

    integer fd, m0, n0, k, offset, nbeats, gbase, start_cycle;
    initial begin
        stress=$test$plusargs("STRESS");
        if (!$value$plusargs("packet=%s",path)) $fatal;
        $readmemh(path,packet);
        if (!$value$plusargs("gold=%s",path)) $fatal;
        $readmemh(path,golden);
        if (!$value$plusargs("schedule=%s",path)) $fatal;
        fd=$fopen(path,"r");
        if(!fd) $fatal;
        repeat(4) @(negedge clk_compute);
        rst_compute=0;
        @(negedge clk_compute);
        for(integer i=1;i<=48;i=i+1) begin
            if ($fscanf(fd,"%d %d %d %d %d %d",m0,n0,k,offset,nbeats,gbase)!=6) $fatal;
            if(!quiescent || !work_ready) $fatal(1,"no clean start");
            work_m0=m0; work_n0=n0; work_k_total=k; work_tag=i;
            received=0; gold_base=gbase; input_beats=0; mac_beats=0; overlap_beats=0;
            src_stall=0; src_empty=0; dst_stall=0; output_beats=0; result_fire=0;
            active=1; work_valid=1; sending_done=0; start_cycle=cycle+1;
            @(posedge clk_compute);
            if(!work_ready) $fatal(1,"request missed");
            @(negedge clk_compute);
            work_valid=0;
            fork
                send_packet(offset,nbeats);
                begin
                    while(!work_rsp_valid) begin
                        m_axis_tready=!stress || (cycle%7<3);
                        @(negedge clk_compute);
                    end
                    m_axis_tready=0;
                end
            join
            if(!sending_done || work_rsp_tag!==work_tag || work_rsp_bytes!==11'd1024 ||
                    received!=256 || output_beats!=128 || input_beats!=nbeats ||
                    mac_beats!=k || result_fire!=256 || (overlap_beats!=0)!=(OVERLAP_LOAD && k>64))
                $fatal(1,"work counts or response mismatch tag=%d",work_tag);
            work_rsp_ready=1;
            @(negedge clk_compute);
            work_rsp_ready=0;
            if(!quiescent || work_rsp_valid) $fatal(1,"no retirement");
            active=0;
            total_cycles+=cycle-start_cycle+1;
            total_overlap+=overlap_beats;
            $display("PASS T3_WORK tag=%0d cycles=%0d tx=%0d rx=%0d mac=%0d overlap=%0d src_stall=%0d src_empty=%0d dst_stall=%0d",
                work_tag,cycle-start_cycle+1,input_beats,output_beats,mac_beats,overlap_beats,
                src_stall,src_empty,dst_stall);
        end
        $display("PASS T3_COMPLETE works=48 cycles=%0d overlap=%0d",total_cycles,total_overlap);
        $finish;
    end
    initial begin #30000000; $fatal(1,"watchdog"); end
endmodule
