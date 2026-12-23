`include "pio_programs.vh"
`default_nettype none
// UART, SPI and I2C at the same time. The PIOs run SPI and I2C; the UART, both directions, is
// made of logic cells. Two jobs run side by side and share only the baud rate divider:
//   UART in  -> SPI:  every byte received is one single-byte SPI burst
//   I2C -> UART out:  register FE at address 50 is read again and again, each byte is sent
//
// X2Y1: SCK, MOSI, MISO, CS_n, SCK = clk/8. X2Y2: SDA, SCL, about 360 kHz at 50 MHz.
module three_protocols (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [1] en, [2] UART in, 115200 baud at 50 MHz
    output wire [7:0] io_out,  // [2] target NACKs its address, [3] UART out
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0], en = io_in[1];
    wire [3:0] i_data;
    wire i_valid, i_last, s_ready;

    // tick: 8 per UART bit, every 54 clocks. An LFSR (x^6 + x^5 + 1) needs no carry.
    localparam [5:0] DIV_LAST = 6'd21;  // the 53rd state from 1; `tick` is the 54th clock
    reg [5:0] div;
    reg tick;
    // bit_tick: one per bit sent
    reg [2:0] tx_phase;
    reg bit_tick;

    // Receiver. The start bit is shifted along; when it drops out, rx is the byte.
    reg [2:0] line;  // the last one is the oldest
    reg [2:0] rx_phase;
    reg running;
    reg [7:0] rx;  // 8 registers with one reset of their own: one logic tile
    reg full;
    wire sample = running && tick && rx_phase == 3'd7;

    // I2C words as in i2c_to_uart: A0, FE + repeated START, A1, read + NACK + STOP.
    reg [1:0] step;
    reg nack;
    // A result is {byte, ack}, low bit first in beats of 4: UART order, with the ack bit in
    // the start bit's place. So the transmitter needs no buffer, the PIO holds the byte.
    reg [1:0] index;
    reg started;  // not the first bit (or beat) of a result any more
    reg txd;
    reg send;  // step 3; the next result comes long after the step has changed
    wire move = i_valid && (!send || bit_tick);
    wire i_ready = !send || (bit_tick && (index == 2'd3 || i_last));
    wire take = i_valid && i_ready;
    reg waiting;  // no result: the I2C engine may take a word. It does so 14 clocks later at the earliest.
    wire [7:0] b = {1'b1, step[0], 1'b1, {4{step[0]}}, step[1]};

    always @(posedge clk) begin
        if (!rst_n) begin
            div <= 6'd1;
            {tick, bit_tick, running, nack, started} <= 5'd0;
            tx_phase <= 3'd0;
            rx_phase <= 3'd4;  // any value; 4 keeps it in the common reset group
            line <= 3'b111;
            rx <= 8'hFF;
            full <= 1'b0;
            {step, index} <= 4'd0;
            {send, waiting} <= 2'd0;
            txd <= 1'b1;
        end else begin
            tick <= div == DIV_LAST;
            div  <= tick ? 6'd1 : {div[4:0], div[5] ^ div[4]};
            if (tick) tx_phase <= tx_phase + 3'd1;
            bit_tick <= tick && tx_phase == 3'd7;

            line <= {line[1:0], io_in[2]};
            if (!running) running <= line[2] && !line[1] && !full;  // the start bit's edge
            else if (full) running <= 1'b0;
            if (!running) rx_phase <= 3'd3;  // the first sample is half a bit later
            else if (tick) rx_phase <= rx_phase + 3'd1;
            full <= (sample && !rx[0]) || (full && !s_ready);
            if (full && s_ready) rx <= 8'hFF;
            else if (sample) rx <= {line[2], rx[7:1]};

            send <= &step;
            waiting <= !i_valid;
            if (move) started <= !(take && i_last);
            if (take && i_last) step <= step + 2'd1;
            if (move && send) index <= i_last ? 2'd0 : index + 2'd1;
            if (move && !started && !step[0]) nack <= i_data[0];
            if (bit_tick) txd <= !(i_valid && send) || (started && i_data[index]);
        end
    end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`SPI_MODE0_PROG), .MAP(`SPI_MODE0_MAP)) u_spi (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({rx, 1'b1, 2'b00}), .tx_tvalid(full), .tx_tready(s_ready),
        .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    pio_unit #(.LOC("X2Y2.A"), .PROG(`I2C_MASTER_PROG), .DIV(12'd13), .MAP(`I2C_MASTER_MAP)) u_i2c (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({b, 1'b1, step[0], !step[1]}), .tx_tvalid(waiting), .tx_tready(),
        .rx_tdata(i_data), .rx_tvalid(i_valid), .rx_tlast(i_last), .rx_tready(i_ready)
    );
    assign io_out = {4'b0, txd, nack, 2'b0};
    assign io_oeb = 8'b1111_0011;
endmodule
`default_nettype wire
