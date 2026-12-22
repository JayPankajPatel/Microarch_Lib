`timescale 1ns / 1ps
`default_nettype none
// Loads a bridge's bitstream into the fabric RTL and checks it from the pads.
// +mode=0 uart_to_spi, 1 spi_to_uart, 2 uart_to_i2c, 3 i2c_to_uart,
// 4 i2c_to_spi
// +autoreset: rst_n and en are high from power-up, so the chip must reset the design itself
// +addr=<hex> I2C target address (default 50), +stretch=<clocks> maximum clock stretch
// Fabric clock 50 MHz. Row 2 PIO = pin[3:0], row 1 PIO = pin[7:4].
module bridge_tb;
    integer mode = 0, stretch = 0, n = 24, bit_clks, bad = 0;
    reg [6:0] addr = 7'h50;
    reg [2047:0] hex;

    reg clk = 1'b0, resetn = 1'b1, strobe = 1'b0, rst_n = 1'b0, en = 1'b0;
    reg autoreset = 1'b0;
    reg [31:0] cfg = 0;
    always #10 clk = !clk;

    // Pads: undriven lines are pulled up.
    wire [7:0] pin_out, pin_oe;
    reg uart_rx = 1'b1, miso = 1'b1, sda_low = 1'b0, scl_low = 1'b0;
    wire [7:0] line = (pin_out & pin_oe) | ~pin_oe;
    wire is_i2c = mode >= 2;
    wire is_spi = mode <= 1 || mode == 4;
    reg [1:0] sel = 2'b10;  // register select pads of i2c_to_spi
    wire [7:0] reg_want = mode == 4 ? {6'b001010, sel} : 8'hFE;
    wire absent = is_i2c && addr != 7'h50;
    wire sda = line[0] & !sda_low, scl = line[1] & !scl_low;
    // SPI is on the row 2 PIO, or on row 1 when I2C has row 2.
    wire [3:0] spi = is_i2c ? line[7:4] : line[3:0];
    wire sck = spi[0], mosi = spi[1], cs_n = spi[3];
    wire uart_tx = line[4];
    wire [7:0] pin_in = mode == 4 ? {cs_n, miso, mosi, sck, 2'b11, scl, sda} :
                        is_i2c ? {3'b111, uart_rx, 2'b11, scl, sda}
                               : {3'b111, uart_rx, cs_n, miso, mosi, sck};
    wire [7:0] pad;
    eFPGA_top dut (
        .I_top(pad), .T_top(), .O_top({4'b0, sel, en | autoreset, rst_n | autoreset}),
        .pin_in(pin_in), .pin_out(pin_out), .pin_oe(pin_oe),
        .A_config_C(), .B_config_C(), .CLK(clk), .resetn(resetn),
        .SelfWriteStrobe(strobe), .SelfWriteData(cfg), .Rx(1'b1), .ComActive(), .ReceiveLED(),
        .s_clk(1'b0), .s_data(1'b0)
    );

    task fail(input [8*40-1:0] what);
        begin bad = bad + 1; $display("BAD at %0t: %0s", $time, what); end
    endtask

    // Expected and observed bytes. want: what must come out; got counts them.
    reg [7:0] want [0:4095];
    integer n_want = 0, n_got = 0;
    task expect_byte(input [7:0] v); begin want[n_want] = v; n_want = n_want + 1; end endtask
    task got_byte(input [7:0] v);
        begin
            if (n_got >= n_want) fail("byte nobody sent");
            else if (v !== want[n_got]) begin
                fail("wrong byte"); $display("    %0d: got %h want %h", n_got, v, want[n_got]);
            end
            n_got = n_got + 1;
        end
    endtask

    // UART, both directions
    task uart_send(input [7:0] v);
        integer j;
        begin
            expect_byte(v);
            uart_rx = 1'b0; repeat (bit_clks) @(negedge clk);
            for (j = 0; j < 8; j = j + 1) begin uart_rx = v[j]; repeat (bit_clks) @(negedge clk); end
            uart_rx = 1'b1; repeat (bit_clks) @(negedge clk);
        end
    endtask
    reg [7:0] ub;
    integer ui;
    always begin
        wait (en && (mode == 1 || mode == 3)); @(negedge uart_tx);
        repeat (bit_clks / 2) @(negedge clk);
        if (uart_tx !== 1'b0) fail("UART start bit");
        for (ui = 0; ui < 8; ui = ui + 1) begin repeat (bit_clks) @(negedge clk); ub[ui] = uart_tx; end
        repeat (bit_clks) @(negedge clk);
        if (uart_tx !== 1'b1) fail("UART stop bit");
        // An absent I2C target leaves SDA high: the read returns FF.
        if (absent) begin n_got = n_got + 1; if (ub !== 8'hFF) fail("absent target must read FF"); end
        else got_byte(ub);
    end

    // SPI mode 0 target
    reg [7:0] sin, sout, reply;  // sout shifts, reply keeps the whole byte
    integer sbits = 0, bursts = 0;
    always @(negedge cs_n) if (en && is_spi) begin
        if (sck !== 1'b0) fail("SCK high when CS_n falls");
        sbits = 0; reply = $random; sout = reply; miso = sout[7];
    end
    always @(posedge sck) if (en && is_spi && !cs_n) begin
        sin = {sin[6:0], mosi}; sbits = sbits + 1;
        if (sbits % 8 == 0) begin
            if (mode != 1) got_byte(sin);
            else begin
                if (sin !== (sbits == 8 ? 8'h9F : 8'h00)) fail("SPI command byte");
                if (sbits > 8) expect_byte(reply);
            end
        end
    end
    always @(negedge sck) if (en && is_spi && !cs_n) begin
        if (sbits % 8 == 0) begin reply = $random; sout = reply; end else sout = sout << 1;
        miso = sout[7];
    end
    always @(posedge cs_n) if (en && is_spi && $time > 0) begin
        if (sck !== 1'b0) fail("SCK high when CS_n rises");
        if (sbits != (mode == 1 ? 32 : 8)) fail("SPI burst length");
        bursts = bursts + 1;
    end
    always @(mosi) if (en && is_spi && !cs_n && sck) fail("MOSI moved while SCK high");

    // I2C target: one register pointer, one random byte per read. Checks the
    // Fast-mode (400 kHz) bus timing from the UM10204 table on every edge.
    integer ibit = 0, starts = 0, restarts = 0, stops = 0;
    reg busy = 1'b0, selected = 1'b0, reading = 1'b0, first = 1'b0, after_sr = 1'b0;
    reg [7:0] ish, iout, reg_ptr;
    time t_scl_r = 0, t_scl_f = 0, t_sda = 0, t_start = 0, t_stop = 0, t_period = 0;
    time min_period = 1000000;
    task need(input time got, input time lim, input [8*40-1:0] what);
        if (got < lim) begin fail(what); $display("    %0d ns, spec %0d ns", got, lim); end
    endtask
    always @(negedge sda) if (en && is_i2c && scl) begin
        #0 if (scl) begin
            if (busy) begin restarts = restarts + 1; need($time - t_scl_r, 600, "tSU;STA"); end
            else begin starts = starts + 1; if (stops > 0) need($time - t_stop, 1300, "tBUF"); end
            after_sr = busy; busy = 1'b1; first = 1'b1; selected = 1'b0; reading = 1'b0; ibit = 0;
            t_start = $time; t_period = 0;
        end
    end
    always @(posedge sda) if (en && is_i2c && scl) begin
        #0 if (scl && busy) begin
            stops = stops + 1; busy = 1'b0; selected = 1'b0; t_stop = $time;
            need($time - t_scl_r, 600, "tSU;STO");
        end
    end
    always @(sda) if (en && is_i2c) t_sda = $time;
    always @(posedge scl) if (en && is_i2c && busy) begin
        need($time - t_scl_f, 1300, "tLOW"); need($time - t_sda, 100, "tSU;DAT");
        t_scl_r = $time;
        if (t_period != 0) begin
            need($time - t_period, 2500, "SCL period");
            if ($time - t_period < min_period) min_period = $time - t_period;
        end
        t_period = $time;
        ibit = ibit + 1;
        if (ibit <= 8) ish = {ish[6:0], sda};
        else if (selected && reading && !first && sda !== 1'b1) fail("last read byte must be NACKed");
    end
    integer hold;
    always @(negedge scl) if (en && is_i2c && busy) begin
        t_scl_f = $time;
        if (ibit == 0) need($time - t_start, 600, "tHD;STA");
        else need($time - t_scl_r, 600, "tHIGH");
        if (stretch > 0 && selected) begin
            scl_low = 1'b1; hold = {$random} % stretch;
        end
        #300;  // target data valid delay
        if (ibit == 8) begin
            if (first) begin
                if (ish[0] && !after_sr) fail("read without repeated START");
                selected = (ish[7:1] == addr); reading = ish[0]; sda_low = selected;
            end else if (selected && !reading) begin
                sda_low = 1'b1; reg_ptr = ish;
                if (mode == 2) got_byte(ish);
                else if (ish !== reg_want) fail("register address");
            end else sda_low = 1'b0;
        end else if (ibit == 9) begin
            ibit = 0; sda_low = 1'b0;
            if (selected && reading && first) begin
                if (reg_ptr !== reg_want) fail("read without register address");
                iout = $random; expect_byte(iout); sda_low = !iout[7];
            end
            first = 1'b0;
        end else if (selected && reading && !first) sda_low = !iout[7-ibit];
        if (scl_low) begin repeat (hold) @(negedge clk); scl_low = 1'b0; end
    end

    reg [7:0] mem [0:16383];
    integer i;
    initial begin
        if (!$value$plusargs("bitstream_hex=%s", hex)) $fatal;
        if ($value$plusargs("mode=%d", mode)) ;
        if ($value$plusargs("addr=%h", addr)) ;
        if ($value$plusargs("stretch=%d", stretch)) ;
        if ($value$plusargs("n=%d", n)) ;
        if ($value$plusargs("sel=%b", sel)) ;
        autoreset = $test$plusargs("autoreset");
        bit_clks = is_i2c ? 432 : 8;
        $readmemh(hex, mem);
        repeat (4) @(posedge clk); resetn = 1'b0; repeat (4) @(posedge clk); resetn = 1'b1;
        repeat (20) @(posedge clk);
        for (i = 0; i < 16384; i = i + 4) begin
            @(negedge clk) cfg = {mem[i], mem[i+1], mem[i+2], mem[i+3]};
            repeat (2) @(negedge clk); strobe = 1'b1; @(negedge clk) strobe = 1'b0;
            repeat (2) @(negedge clk);
        end
`ifdef TT_TOP
        wait (!dut.loading);  // tt_top/as_efpga_top.v shifts the bitstream in itself
`endif
        // With +autoreset the design starts by itself, so the models must be ready at once.
        if (!autoreset) repeat (100) @(negedge clk);
        rst_n = 1'b1;
        if (!autoreset) repeat (6) @(negedge clk);
        en = 1'b1;
        repeat (40) @(negedge clk);
        if (mode == 0 || mode == 2) begin
            uart_send(8'h00); uart_send(8'hFF); uart_send(8'hA5);
            for (i = 3; i < n; i = i + 1) begin
                uart_send($random); repeat ({$random} % (3 * bit_clks)) @(negedge clk);
            end
            repeat (is_i2c ? 20000 : 400) @(negedge clk);
        end else begin
            fork : waiting
                begin wait (n_got >= n); disable waiting; end
                begin repeat (n * 12000) @(negedge clk); disable waiting; end
            join
        end
        // The free-running readers may have one burst in flight.
        if (mode == 4 && absent) begin
            if (n_got != 0 || starts < 2) fail("NACKed read must retry and not reach SPI");
        end else if (n_got < n || !absent && n_want - n_got > ((mode == 1) ? 3 : (mode >= 3) ? 2 : 0))
            fail("bytes missing");
        if (mode == 4) begin
            if (pad[4] !== absent) fail("NACK pad");
            if (!absent && pad[6] !== want[n_got-1][0]) fail("LSB pad");
            if (!absent && pad[7] !== n_got[0]) fail("count pad");
        end
        if (mode == 3 && pad[2] !== absent) fail("NACK flag");
        $display("mode %0d: want %0d got %0d, bursts %0d, S %0d Sr %0d P %0d, SCL min %0d ns, io_out[2] %b, bad %0d: %s",
                 mode, n_want, n_got, bursts, starts, restarts, stops, is_i2c ? min_period : 0,
                 pad[2], bad, bad == 0 ? "PASS" : "FAIL");
        $finish;
    end
endmodule
`default_nettype wire
