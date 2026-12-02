`timescale 1ns/1ps

// Independent open-drain I2C BFM for playback-enabled codec initialization
// and runtime DAC mute/unmute writes (ES8388 register 0x19).
module tb_es8388_playback_runtime;
    reg clk = 0;
    always #5 clk = ~clk;
    reg rst_n = 0;
    reg start_valid = 0;
    reg dac_play = 0;
    tri1 scl, sda;
    reg slave_sda_low = 0;
    assign sda = slave_sda_low ? 1'b0 : 1'bz;

    wire start_ready, scl_drive_low, sda_drive_low, busy, done, ready;
    wire fault, stop_completed, dac_unmuted;
    wire [3:0] fault_code;
    wire [5:0] ack_count;
    wire [4:0] write_count, write_index;
    wire [1:0] byte_index_out;
    wire [31:0] last_write;
    wire [2:0] phase;
    assign scl = scl_drive_low ? 1'b0 : 1'bz;
    assign sda = sda_drive_low ? 1'b0 : 1'bz;

    es8388_capture_init #(
        .QUARTER_CYCLES(4), .SETTLE_CYCLES(23),
        .BUS_FREE_TIMEOUT_CYCLES(100), .SCL_HIGH_TIMEOUT_CYCLES(100),
        .STOP_TIMEOUT_CYCLES(100), .TOTAL_TIMEOUT_CYCLES(1000000),
        .ENABLE_PLAYBACK(1'b1)
    ) dut (
        .clk(clk), .rst_n(rst_n), .start_valid(start_valid), .scl_in(scl), .sda_in(sda),
        .start_ready(start_ready), .scl_drive_low(scl_drive_low), .sda_drive_low(sda_drive_low),
        .busy(busy), .done(done), .ready(ready), .fault(fault),
        .stop_completed(stop_completed), .fault_code(fault_code), .ack_count(ack_count),
        .write_count(write_count), .write_index(write_index), .byte_index(byte_index_out),
        .last_write(last_write), .phase(phase), .dac_play(dac_play), .dac_unmuted(dac_unmuted)
    );

    reg [15:0] init_words [0:29];
    integer transaction = 0;
    integer byte_index = 0;
    integer bit_index = 0;
    integer observed_stops = 0;
    integer received_acks = 0;
    reg active = 0;
    reg [7:0] byte_acc = 0;

    initial begin
        init_words[0]=16'h02f3; init_words[1]=16'h04c0; init_words[2]=16'h1936;
        init_words[3]=16'h0884; init_words[4]=16'h2bc0; init_words[5]=16'h0005;
        init_words[6]=16'h0140; init_words[7]=16'h0300; init_words[8]=16'h0944;
        init_words[9]=16'h0af0; init_words[10]=16'h0b02; init_words[11]=16'h0c00;
        init_words[12]=16'h0d02; init_words[13]=16'h1802; init_words[14]=16'h1000;
        init_words[15]=16'h1100; init_words[16]=16'h0f30; init_words[17]=16'h0255;
        init_words[18]=16'h1718; init_words[19]=16'h1a0a; init_words[20]=16'h1b0a;
        init_words[21]=16'h2600; init_words[22]=16'h27b8; init_words[23]=16'h2838;
        init_words[24]=16'h2938; init_words[25]=16'h2ab8; init_words[26]=16'h3018;
        init_words[27]=16'h3118; init_words[28]=16'h0200; init_words[29]=16'h040c;
    end

    function automatic [15:0] expected_word(input integer index);
        begin
            if (index < 30) expected_word = init_words[index];
            else if (index == 30) expected_word = 16'h1932;
            else if (index == 31) expected_word = 16'h1936;
            else expected_word = 16'hxxxx;
        end
    endfunction

    function automatic [7:0] expected_byte(input integer trans, input integer pos);
        reg [15:0] word;
        begin
            word = expected_word(trans);
            if (pos == 0) expected_byte = 8'h20;
            else if (pos == 1) expected_byte = word[15:8];
            else expected_byte = word[7:0];
        end
    endfunction

    always @(negedge sda) begin
        if (rst_n && scl === 1'b1 && !active && !slave_sda_low) begin
            if (transaction >= 32) $fatal(1, "unexpected extra codec transaction");
            active = 1;
            byte_index = 0;
            bit_index = 0;
            byte_acc = 0;
        end
    end

    always @(posedge scl) begin
        if (rst_n && active) begin
            if (bit_index < 8) begin
                if (sda !== 1'b0 && sda !== 1'b1) $fatal(1, "unknown I2C data");
                byte_acc = {byte_acc[6:0], sda};
                bit_index = bit_index + 1;
                if (bit_index == 8 && byte_acc !== expected_byte(transaction, byte_index))
                    $fatal(1, "I2C data transaction=%0d byte=%0d got=%02x expected=%02x",
                           transaction, byte_index, byte_acc, expected_byte(transaction, byte_index));
            end else if (bit_index == 8) begin
                if (sda !== 1'b0) $fatal(1, "I2C ACK missing transaction=%0d byte=%0d", transaction, byte_index);
                received_acks = received_acks + 1;
                bit_index = 9;
            end else begin
                $fatal(1, "unexpected SCL pulse inside I2C byte");
            end
        end
    end

    always @(negedge scl) begin
        if (rst_n && active) begin
            if (bit_index == 8) slave_sda_low = 1;
            else if (bit_index == 9) begin
                slave_sda_low = 0;
                byte_index = byte_index + 1;
                bit_index = 0;
                byte_acc = 0;
            end
        end
    end

    always @(posedge sda) begin
        if (rst_n && scl === 1'b1 && active && !sda_drive_low) begin
            if (byte_index != 3)
                $fatal(1, "malformed STOP transaction=%0d bytes=%0d bits=%0d", transaction, byte_index, bit_index);
            active = 0;
            transaction = transaction + 1;
            observed_stops = observed_stops + 1;
        end
    end

    task automatic reset_case;
        begin
            @(negedge clk);
            rst_n = 0;
            start_valid = 0;
            dac_play = 0;
            slave_sda_low = 0;
            active = 0;
            transaction = 0;
            byte_index = 0;
            bit_index = 0;
            observed_stops = 0;
            received_acks = 0;
            byte_acc = 0;
            repeat (4) @(negedge clk);
            rst_n = 1;
            wait (start_ready);
        end
    endtask

    initial begin : run_test
        integer old_stops;
        reset_case();
        @(negedge clk);
        start_valid = 1;
        @(negedge clk);
        start_valid = 0;
        wait (ready && done);
        #1;
        if (fault || fault_code || !stop_completed || write_count != 30 || ack_count != 63 ||
            transaction != 30 || observed_stops != 30 || received_acks != 90 ||
            last_write !== 32'h001d040c || dac_unmuted)
            $fatal(1, "playback-enabled init mismatch writes=%0d acks=%0d trans=%0d last=%08x",
                   write_count, ack_count, transaction, last_write);

        // Unmute request writes R19=0x32 and only publishes dac_unmuted after
        // ACKed bytes, STOP bus-free proof, and settle interval have completed.
        old_stops = observed_stops;
        @(negedge clk);
        dac_play = 1;
        wait (busy);
        if (dac_unmuted) $fatal(1, "unmute state changed before I2C completion");
        wait (dac_unmuted);
        #1;
        if (fault || write_count != 1 || ack_count != 3 || transaction != 31 ||
            observed_stops != old_stops + 1 || received_acks != 93 ||
            last_write !== 32'h00001932 || busy)
            $fatal(1, "runtime unmute mismatch writes=%0d acks=%0d last=%08x",
                   write_count, ack_count, last_write);

        // Mute request must likewise remain pending until R19=0x36 is ACKed
        // and stopped; no stale unmute completion may satisfy it.
        old_stops = observed_stops;
        @(negedge clk);
        dac_play = 0;
        wait (busy);
        if (!dac_unmuted) $fatal(1, "mute state changed before I2C completion");
        wait (!dac_unmuted);
        #1;
        if (fault || write_count != 1 || ack_count != 3 || transaction != 32 ||
            observed_stops != old_stops + 1 || received_acks != 96 ||
            last_write !== 32'h00001936 || busy)
            $fatal(1, "runtime mute mismatch writes=%0d acks=%0d last=%08x",
                   write_count, ack_count, last_write);
        repeat (100) @(negedge clk);
        if (transaction != 32 || dac_unmuted || fault || busy)
            $fatal(1, "runtime mute repeated or left unsafe terminal state");
        $display("PASS: ENABLE_PLAYBACK extended init and ACKed R19 32/36 mute cycles");
        $finish;
    end

    initial begin
        #30000000;
        $fatal(1, "playback codec I2C test timeout");
    end
endmodule
