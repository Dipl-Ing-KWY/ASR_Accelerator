`default_nettype none
// Test-only ES8388 initialization. The wrapper implements open-drain pads.
module es8388_capture_init #(
    parameter integer QUARTER_CYCLES=250,
    parameter integer SETTLE_CYCLES=5000000,
    parameter integer BUS_FREE_TIMEOUT_CYCLES=5000000,
    parameter integer SCL_HIGH_TIMEOUT_CYCLES=50000,
    parameter integer STOP_TIMEOUT_CYCLES=50000,
    parameter integer TOTAL_TIMEOUT_CYCLES=50000000,
    parameter bit ENABLE_PLAYBACK=0
) (
    input wire logic clk, rst_n, start_valid, scl_in, sda_in,
    output logic start_ready, scl_drive_low, sda_drive_low, busy, done, ready,
    output logic fault, stop_completed,
    output logic [3:0] fault_code,
    output logic [5:0] ack_count,
    output logic [4:0] write_count, write_index,
    output logic [1:0] byte_index,
    output logic [31:0] last_write,
    output logic [2:0] phase,
    input wire logic dac_play,
    output logic dac_unmuted
);
    localparam [2:0] P_IDLE=0,P_WAIT_BUS=1,P_TRANSFER=2,P_STOP=3,
                     P_SETTLE=4,P_DONE=5,P_FAILED=6;
    localparam [3:0] E_NACK=1,E_BUS_BUSY=2,E_SCL_TIMEOUT=3,E_STOP_TIMEOUT=4,E_TOTAL_TIMEOUT=5;
    localparam [3:0] I_IDLE=0,I_START=1,I_BIT_LOW=2,I_BIT_RISE=3,
        I_BIT_HIGH=4,I_BIT_FALL=5,I_ACK_LOW=6,I_ACK_RISE=7,I_ACK_HIGH=8,
        I_ACK_FALL=9,I_STOP_LOW=10,I_STOP_RISE=11,I_STOP_HIGH=12,I_FINISH=13,I_STOP_PRE=14,I_STOP_WAIT=15;
    function automatic [15:0] config_word(input [4:0] idx);
        case (idx)
             0:config_word=16'h02f3;  1:config_word=16'h04c0;
             2:config_word=16'h1936;  3:config_word=16'h0884;
             4:config_word=16'h2bc0;  5:config_word=16'h0005;
             6:config_word=16'h0140;  7:config_word=16'h0300;
             8:config_word=16'h0944;  9:config_word=16'h0af0;
            10:config_word=16'h0b02; 11:config_word=16'h0c00;
            12:config_word=16'h0d02; 13:config_word=16'h1802;
            14:config_word=16'h1000; 15:config_word=16'h1100;
            16:config_word=16'h0f30; 17:config_word=16'h0255;
            18:config_word=16'h1718; 19:config_word=16'h1a0a;
            20:config_word=16'h1b0a; 21:config_word=16'h2600;
            22:config_word=16'h27b8; 23:config_word=16'h2838;
            24:config_word=16'h2938; 25:config_word=16'h2ab8;
            26:config_word=16'h3018; 27:config_word=16'h3118;
            28:config_word=16'h0200; 29:config_word=16'h040c;
            default:config_word=0;
        endcase
    endfunction
    (* ASYNC_REG="TRUE" *) logic [1:0] scl_sync, sda_sync;
    logic [3:0] state;
    logic [2:0] bit_index;
    logic [7:0] tx_byte;
    logic [31:0] quarter_count, wait_count, total_count, settle_count, free_count;
    logic [1:0] reset_qualified;
    logic consumed, runtime_write, dac_requested;
    wire tick = quarter_count == QUARTER_CYCLES-1;
    wire [15:0] current = runtime_write ? (dac_requested ? 16'h1932 : 16'h1936) :
                          config_word(write_index);
    wire nack_now = phase == P_TRANSFER && state == I_ACK_HIGH && tick &&
                    scl_sync[1] && wait_count != SCL_HIGH_TIMEOUT_CYCLES-1 &&
                    (sda_sync[1] !== 1'b0);
    wire local_timeout = (phase == P_WAIT_BUS && wait_count == BUS_FREE_TIMEOUT_CYCLES-1) ||
        (phase == P_TRANSFER && (state == I_BIT_HIGH || state == I_ACK_HIGH) &&
         wait_count == SCL_HIGH_TIMEOUT_CYCLES-1) ||
        (phase == P_STOP && wait_count == STOP_TIMEOUT_CYCLES-1);
    wire total_timeout = !fault && total_count == TOTAL_TIMEOUT_CYCLES-1;
    assign start_ready = reset_qualified[1] && !consumed && !busy && !done;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin scl_sync <= 0; sda_sync <= 0; end
        else begin scl_sync <= {scl_sync[0],scl_in}; sda_sync <= {sda_sync[0],sda_in}; end
    end
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            scl_drive_low<=0; sda_drive_low<=0; busy<=0; done<=0; ready<=0;
            fault<=0; stop_completed<=0; fault_code<=0; ack_count<=0;
            write_count<=0; write_index<=0; byte_index<=0; last_write<=0;
            phase<=P_IDLE; state<=I_IDLE; bit_index<=7; tx_byte<=8'h20;
            quarter_count<=0; wait_count<=0; total_count<=0; settle_count<=0; free_count<=0;
            reset_qualified<=0; consumed<=0;
            runtime_write<=0; dac_requested<=0; dac_unmuted<=0;
        end else begin
            reset_qualified <= {reset_qualified[0],1'b1};
            if (start_valid && start_ready) begin
                consumed<=1; busy<=1; phase<=P_WAIT_BUS; state<=I_IDLE;
                quarter_count<=0; wait_count<=0; total_count<=0; free_count<=0;
            end
            if (ENABLE_PLAYBACK && phase == P_DONE && !busy && !fault && dac_play != dac_unmuted) begin
                runtime_write<=1; dac_requested<=dac_play;
                busy<=1; phase<=P_WAIT_BUS; state<=I_IDLE;
                quarter_count<=0; wait_count<=0; total_count<=0; free_count<=0;
                write_index<=0; write_count<=0; ack_count<=0; stop_completed<=0;
                byte_index<=0; bit_index<=7; tx_byte<=8'h20;
            end
            if (busy) begin
                if (total_count < TOTAL_TIMEOUT_CYCLES) total_count<=total_count+1'b1;
                if (!total_timeout || local_timeout || nack_now) begin
                if (phase == P_WAIT_BUS) begin
                    scl_drive_low<=0; sda_drive_low<=0;
                    if (wait_count == BUS_FREE_TIMEOUT_CYCLES-1) begin
                        fault<=1; fault_code<=E_BUS_BUSY; busy<=0; done<=1; phase<=P_FAILED;
                    end else begin
                        wait_count<=wait_count+1'b1;
                        if (scl_sync[1] && sda_sync[1]) begin
                            if (free_count == 2*QUARTER_CYCLES-1) begin
                                phase<=P_TRANSFER; state<=I_START; quarter_count<=0; wait_count<=0; free_count<=0;
                            end else free_count<=free_count+1'b1;
                        end else free_count<=0;
                    end
                end else if (phase == P_SETTLE) begin
                    if (settle_count == SETTLE_CYCLES-1) begin
                        ready<=1; done<=1; busy<=0; phase<=P_DONE;
                        if (runtime_write) begin
                            dac_unmuted<=dac_requested;
                            runtime_write<=0;
                        end
                    end else settle_count<=settle_count+1'b1;
                end else if (phase == P_TRANSFER || phase == P_STOP) begin
                    if (tick) quarter_count<=0; else quarter_count<=quarter_count+1'b1;
                    if (phase == P_STOP) begin
                        if (wait_count < STOP_TIMEOUT_CYCLES) wait_count<=wait_count+1'b1;
                        if (wait_count == STOP_TIMEOUT_CYCLES-1) begin
                            scl_drive_low<=0; sda_drive_low<=0; busy<=0; done<=1; phase<=P_FAILED;
                            if (!fault) begin fault<=1; fault_code<=E_STOP_TIMEOUT; end
                        end
                    end else if (state == I_BIT_HIGH || state == I_ACK_HIGH) begin
                        if (wait_count == SCL_HIGH_TIMEOUT_CYCLES-1) begin
                            if (!fault) begin fault<=1; fault_code<=E_SCL_TIMEOUT; end
                            phase<=P_STOP; state<=I_STOP_PRE; wait_count<=0; quarter_count<=0;
                        end else if (!scl_sync[1]) wait_count<=wait_count+1'b1;
                        else wait_count<=0;
                    end else wait_count<=0;
                    if (tick && !(phase == P_STOP && wait_count == STOP_TIMEOUT_CYCLES-1) &&
                        !(phase == P_TRANSFER && (state == I_BIT_HIGH || state == I_ACK_HIGH) &&
                          wait_count == SCL_HIGH_TIMEOUT_CYCLES-1)) begin
                        case (state)
                            I_START: begin sda_drive_low<=1; state<=I_BIT_LOW; end
                            I_BIT_LOW: begin scl_drive_low<=1; sda_drive_low<=!tx_byte[bit_index]; state<=I_BIT_RISE; end
                            I_BIT_RISE: begin scl_drive_low<=0; state<=I_BIT_HIGH; end
                            I_BIT_HIGH: if (scl_sync[1]) state<=I_BIT_FALL;
                            I_BIT_FALL: begin
                                scl_drive_low<=1;
                                if (bit_index==0) state<=I_ACK_LOW;
                                else begin bit_index<=bit_index-1'b1; state<=I_BIT_LOW; end
                            end
                            I_ACK_LOW: begin sda_drive_low<=0; state<=I_ACK_RISE; end
                            I_ACK_RISE: begin scl_drive_low<=0; state<=I_ACK_HIGH; end
                            I_ACK_HIGH: if (scl_sync[1]) begin
                                if (sda_sync[1] !== 1'b0) begin
                                    fault<=1; fault_code<=E_NACK; phase<=P_STOP;
                                    state<=I_STOP_PRE; wait_count<=0;
                                end else begin
                                    if (ack_count != 63) ack_count<=ack_count+1'b1;
                                    state<=I_ACK_FALL;
                                end
                            end
                            I_ACK_FALL: begin
                                scl_drive_low<=1; bit_index<=7;
                                if (byte_index==2) begin phase<=P_STOP; state<=I_STOP_LOW; wait_count<=0; end
                                else begin
                                    byte_index<=byte_index+1'b1;
                                    if (byte_index==0) tx_byte<=current[15:8]; else tx_byte<=current[7:0];
                                    state<=I_BIT_LOW;
                                end
                            end
                            I_STOP_PRE: begin scl_drive_low<=1; state<=I_STOP_LOW; end
                            I_STOP_LOW: begin scl_drive_low<=1; sda_drive_low<=1; state<=I_STOP_RISE; end
                            I_STOP_RISE: begin scl_drive_low<=0; state<=I_STOP_WAIT; end
                            I_STOP_WAIT: if (scl_sync[1]) state<=I_STOP_HIGH;
                            I_STOP_HIGH: begin sda_drive_low<=0; free_count<=0; state<=I_FINISH; end
                            I_FINISH: if (scl_sync[1] && sda_sync[1] && free_count >= QUARTER_CYCLES) begin
                                stop_completed<=1;
                                if (fault) begin busy<=0; done<=1; phase<=P_FAILED; end
                                else begin
                                    write_count<=write_count+1'b1;
                                    last_write<={11'b0,write_index, current};
                                    if (runtime_write || write_index==(ENABLE_PLAYBACK ? 29 : 17)) begin
                                        phase<=P_SETTLE; settle_count<=0;
                                    end
                                    else begin
                                        write_index<=write_index+1'b1; byte_index<=0; bit_index<=7;
                                        tx_byte<=8'h20; stop_completed<=0; phase<=P_WAIT_BUS;
                                        state<=I_IDLE; wait_count<=0;
                                    end
                                end
                            end
                            default: begin scl_drive_low<=0; sda_drive_low<=0; fault<=1; fault_code<=E_TOTAL_TIMEOUT; busy<=0; done<=1; phase<=P_FAILED; end
                        endcase
                    end
                end
                if (phase == P_STOP && state == I_FINISH) begin
                    if (scl_sync[1] && sda_sync[1]) begin
                        if (free_count < QUARTER_CYCLES) free_count<=free_count+1'b1;
                    end else free_count<=0;
                end
                end
                if (total_timeout && !local_timeout && !nack_now) begin
                    if (!fault) begin fault<=1; fault_code<=E_TOTAL_TIMEOUT; end
                    if (phase == P_TRANSFER) begin phase<=P_STOP; state<=I_STOP_PRE; wait_count<=0; quarter_count<=0; end
                    else if (phase == P_STOP) begin
                        wait_count<=wait_count+1'b1;
                    end
                    else begin scl_drive_low<=0; sda_drive_low<=0; busy<=0; done<=1; ready<=0; phase<=P_FAILED; end
                end
            end
        end
    end
`ifndef SYNTHESIS
    initial if (QUARTER_CYCLES<2 || SETTLE_CYCLES<1 || BUS_FREE_TIMEOUT_CYCLES<1 ||
        SCL_HIGH_TIMEOUT_CYCLES<1 || STOP_TIMEOUT_CYCLES<1 || TOTAL_TIMEOUT_CYCLES<1)
        $fatal(1,"ES8388 timing parameters must be positive");
`endif
endmodule
`default_nettype wire
