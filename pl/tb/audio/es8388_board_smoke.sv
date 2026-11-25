// ES8388 physical ADC experiment, not a frozen deployment profile.
// aud_bclk/lrc/adcdat are codec outputs; external logic supplies 12.288 MHz MCLK.
module es8388_board_smoke #(
    parameter integer WATCHDOG_CYCLES = 100_000_000
) (
    input wire clk, start, aud_bclk, aud_lrc, aud_adcdat,
    inout wire aud_scl, aud_sda,
    output wire done, pass,
    output wire [31:0] signature, sample_count, first_sample, last_sample, diagnostics
);
    // The values follow the recording guide, except R08=84 explicitly selects
    // MCLK/4 and R0C=00 selects LADC/RADC (the guide's 40 duplicates LADC).
    // R2B=C0 selects ADC as the shared LRCK source with DAC DLL powered down.
    function automatic [15:0] config_word(input [4:0] index);
        case (index)
            0: config_word=16'h02f3;  1: config_word=16'h04c0;
            2: config_word=16'h1936;  3: config_word=16'h0884;
            4: config_word=16'h2bc0;  5: config_word=16'h0005;
            6: config_word=16'h0140;  7: config_word=16'h0300;
            8: config_word=16'h0944;  9: config_word=16'h0af0;
           10: config_word=16'h0b02; 11: config_word=16'h0c00;
           12: config_word=16'h0d02; 13: config_word=16'h1802;
           14: config_word=16'h1000; 15: config_word=16'h1100;
           16: config_word=16'h0f30; 17: config_word=16'h0255;
           default: config_word=16'h0000;
        endcase
    endfunction
    // Open drain only. Quarter periods are 250 50 MHz cycles = 50 kHz.
    reg scl_low, sda_low;
    reg done_q, pass_q;
    assign aud_scl = scl_low && !done_q ? 1'b0 : 1'bz;
    assign aud_sda = sda_low && !done_q ? 1'b0 : 1'bz;
    (* ASYNC_REG="TRUE" *) reg [1:0] scl_sync, sda_sync;
    always @(posedge clk or negedge start) begin
        if (!start) begin scl_sync<=0; sda_sync<=0; end
        else begin scl_sync<={scl_sync[0],aud_scl}; sda_sync<={sda_sync[0],aud_sda}; end
    end
    localparam I_IDLE=0, I_START=1, I_BIT_LOW=2, I_BIT_RISE=3,
               I_BIT_HIGH=4, I_BIT_FALL=5, I_ACK_LOW=6, I_ACK_RISE=7,
               I_ACK_HIGH=8, I_ACK_FALL=9, I_STOP_LOW=10,
               I_STOP_RISE=11, I_STOP_HIGH=12, I_FINISH=13, I_FAIL=14, I_STOP_PRE=15;
    reg [3:0] istate;
    reg [7:0] tick_count;
    reg [4:0] config_index;
    reg [1:0] byte_index;
    reg [2:0] bit_index;
    reg [7:0] tx_byte;
    reg i2c_complete, i2c_failed, nack_pending;
    reg [7:0] i2c_detail;
    wire tick = tick_count == 249;
    wire [15:0] current_config = config_word(config_index);
    always @(posedge clk or negedge start) begin
        if (!start) begin
            istate<=I_IDLE; tick_count<=0; scl_low<=0; sda_low<=0;
            config_index<=0; byte_index<=0; bit_index<=7; tx_byte<=8'h20;
            i2c_complete<=0; i2c_failed<=0; nack_pending<=0; i2c_detail<=0;
        end else begin
            if (tick) tick_count<=0; else tick_count<=tick_count+1'b1;
            if (tick && !i2c_complete && !i2c_failed) case (istate)
                I_IDLE: begin
                    scl_low<=0; sda_low<=0;
                    if (scl_sync[1] && sda_sync[1]) istate<=I_START;
                end
                I_START: begin sda_low<=1; istate<=I_BIT_LOW; end
                I_BIT_LOW: begin scl_low<=1; sda_low<=!tx_byte[bit_index]; istate<=I_BIT_RISE; end
                I_BIT_RISE: begin scl_low<=0; istate<=I_BIT_HIGH; end
                I_BIT_HIGH: if (scl_sync[1]) istate<=I_BIT_FALL;
                I_BIT_FALL: begin
                    scl_low<=1;
                    if (bit_index==0) istate<=I_ACK_LOW;
                    else begin bit_index<=bit_index-1'b1; istate<=I_BIT_LOW; end
                end
                I_ACK_LOW: begin sda_low<=0; istate<=I_ACK_RISE; end
                I_ACK_RISE: begin scl_low<=0; istate<=I_ACK_HIGH; end
                I_ACK_HIGH: if (scl_sync[1]) begin
                    if (sda_sync[1] !== 1'b0) begin
                        i2c_detail<={1'b0,config_index,byte_index}; nack_pending<=1; istate<=I_STOP_PRE;
                    end else istate<=I_ACK_FALL;
                end
                I_ACK_FALL: begin
                    scl_low<=1; bit_index<=7;
                    if (byte_index==2) istate<=I_STOP_LOW;
                    else begin
                        byte_index<=byte_index+1'b1;
                        if (byte_index==0) tx_byte<=current_config[15:8];
                        else tx_byte<=current_config[7:0];
                        istate<=I_BIT_LOW;
                    end
                end
                I_STOP_PRE: begin scl_low<=1; sda_low<=0; istate<=I_STOP_LOW; end
                I_STOP_LOW: begin scl_low<=1; sda_low<=1; istate<=I_STOP_RISE; end
                I_STOP_RISE: begin scl_low<=0; if (scl_sync[1]) istate<=I_STOP_HIGH; end
                I_STOP_HIGH: begin sda_low<=0; istate<=I_FINISH; end
                I_FINISH: begin
                    if (nack_pending) i2c_failed<=1;
                    else if (config_index==17) i2c_complete<=1;
                    else begin config_index<=config_index+1'b1; byte_index<=0;
                        bit_index<=7; tx_byte<=8'h20; istate<=I_IDLE; end
                end
                I_FAIL: begin scl_low<=0; sda_low<=0; i2c_failed<=1; end
                default: begin scl_low<=0; sda_low<=0; i2c_failed<=1; end
            endcase
        end
    end

    // Allow 100 ms analogue settling after the last I2C transaction.
    reg [22:0] settle_count;
    reg capture_go;
    always @(posedge clk or negedge start) begin
        if (!start) begin settle_count<=0; capture_go<=0; end
        else if (i2c_complete && !capture_go) begin
            if (settle_count==4999999) capture_go<=1;
            else settle_count<=settle_count+1'b1;
        end
    end
    wire [2:0] state;
    wire fault_valid, capture_cleanup_done; wire [3:0] first_fault;
    wire axis_valid, axis_last; wire [31:0] axis_data; wire [3:0] axis_keep;
    wire snap_ready, snap_valid, snap_saturated;
    wire [31:0] snap_count, snap_drops;
    reg snap_request;
    audio_capture_top #(.SAMPLE_BITS(24),.SLOT_EDGES(32),.MSB_DELAY(1),
        .CHANNEL_LEVEL(1'b0),.INDEX_BITS(32),.PERIOD_SAMPLES(64),
        .FIFO_DEPTH(16),.USE_XPM(1'b1)) capture (
        .clk_sample(aud_bclk),.clk_audio(clk),.rst_n(start && capture_go),.lrck(aud_lrc),.sd(aud_adcdat),
        .configure(capture_go && state==0),.start(capture_go && state==1),
        .stop(1'b0),.clear_fault(1'b0),.cancel(1'b0),.profile_valid(1'b1),
        .dma_armed(1'b1),.dma_stopped(1'b1),.restart_ready(1'b1),.external_clock_error(1'b0),
        .requested_epoch(64'd1),.state(state),.active_epoch(),.source_stopped(),.cleanup_done(capture_cleanup_done),
        .fault_valid(fault_valid),.first_fault(first_fault),
        .snapshot_req_valid(snap_request),.snapshot_req_id(64'd1),.snapshot_rsp_ready(1'b1),
        .snapshot_req_ready(snap_ready),.snapshot_rsp_valid(snap_valid),.snapshot_rsp_id(),
        .snapshot_rsp_epoch(),.snapshot_source_count(snap_count),.snapshot_drop_count(snap_drops),
        .snapshot_first_gap_index(),.snapshot_saturated(snap_saturated),
        .m_axis_tvalid(axis_valid),.m_axis_tready(1'b1),.m_axis_tdata(axis_data),
        .m_axis_tkeep(axis_keep),.m_axis_tlast(axis_last)
    );
    // The asynchronous inputs are sampled through two flops. Sticky activity
    // flags and synchronizer baselines clear when start is low; synchronized
    // SCL/SDA and live state fields continue to describe the current state.
    (* ASYNC_REG="TRUE" *) reg [1:0] bclk_sync, lrc_sync, adcdat_sync;
    reg bclk_previous, lrc_previous, adcdat_previous;
    reg bclk_toggled, lrc_toggled, adcdat_toggled;
    reg [2:0] activity_initialized;
    always @(posedge clk or negedge start) begin
        if (!start) begin
            bclk_sync<=0; lrc_sync<=0; adcdat_sync<=0;
            bclk_previous<=0; lrc_previous<=0; adcdat_previous<=0;
            bclk_toggled<=0; lrc_toggled<=0; adcdat_toggled<=0;
            activity_initialized<=0;
        end else begin
            activity_initialized<={activity_initialized[1:0],1'b1};
            bclk_sync<={bclk_sync[0],aud_bclk};
            lrc_sync<={lrc_sync[0],aud_lrc};
            adcdat_sync<={adcdat_sync[0],aud_adcdat};
            bclk_previous<=bclk_sync[1]; lrc_previous<=lrc_sync[1];
            adcdat_previous<=adcdat_sync[1];
            if (activity_initialized[2] && bclk_sync[1]!=bclk_previous) bclk_toggled<=1;
            if (activity_initialized[2] && lrc_sync[1]!=lrc_previous) lrc_toggled<=1;
            if (activity_initialized[2] && adcdat_sync[1]!=adcdat_previous) adcdat_toggled<=1;
        end
    end
    // [31:26] config/settle and observed activity, [25:24] sampled bus,
    // [23:20] I2C state, [19:15] register index, [14:12] capture state,
    // [11] capture cleanup_done, [10:0] reserved zero.
    assign diagnostics={i2c_complete,i2c_failed,capture_go,bclk_toggled,
        lrc_toggled,adcdat_toggled,scl_sync[1],sda_sync[1],istate,
        config_index,state,capture_cleanup_done,11'b0};
    reg [31:0] signature_q, count_q, first_q, last_q;
    reg [31:0] timeout_count;
    reg distinct, snap_sent;
    assign done=done_q; assign pass=pass_q; assign signature=signature_q;
    assign sample_count=count_q; assign first_sample=first_q; assign last_sample=last_q;
    always @(posedge clk or negedge start) begin
        if (!start) begin
            done_q<=0; pass_q<=0; signature_q<=0; count_q<=0; first_q<=0; last_q<=0;
            timeout_count<=0; distinct<=0; snap_request<=0; snap_sent<=0;
        end else if (!done_q) begin
            timeout_count<=timeout_count+1'b1;
            if (axis_valid) begin
                if (count_q==0) first_q<=axis_data;
                if (count_q!=0 && axis_data!=first_q) distinct<=1;
                last_q<=axis_data;
                count_q<=count_q+1'b1;
            end
            if (count_q>=256 && !snap_sent) snap_request<=1;
            if (snap_request && snap_ready) begin snap_request<=0; snap_sent<=1; end
            if (i2c_failed) begin done_q<=1; signature_q<=32'he1000000 | i2c_detail; end
            else if (fault_valid) begin done_q<=1; signature_q<=32'he2000000 | first_fault; end
            else if (axis_valid && (axis_keep!=4'hf || axis_last!=(count_q[5:0]==63) ||
                     axis_data[31:24]!={8{axis_data[23]}})) begin
                done_q<=1; signature_q<=32'he3000000 | count_q[15:0];
            end else if (snap_valid) begin
                done_q<=1;
                if (snap_sent && distinct && snap_count>=256 && snap_drops==0 && !snap_saturated) begin
                    pass_q<=1; signature_q<=32'h4d314144;
                end else signature_q<=32'he4000000 | {30'd0,distinct,snap_saturated};
            end else if (timeout_count==WATCHDOG_CYCLES-1) begin
                done_q<=1; signature_q<=32'he5000000 | count_q[15:0];
            end
        end
    end
endmodule






