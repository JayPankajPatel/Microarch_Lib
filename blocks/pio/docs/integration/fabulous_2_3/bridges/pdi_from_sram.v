`include "pio_programs.vh"
`default_nettype none
// Programmer for an Atmel XMEGA: sends a list of PDI instructions from the chip's own memory and writes the
// device's answers into it. Drawn blind (../../../blind_draw/README.md). Load it with the memory given to the
// design (memory_settings() in blocks/pio/sw/snapshot.py) after filling it (pdi_image() in
// blocks/pio/sw/avr_pdi.py), then read the memory back (replies() there).
//
// X2Y1: pin 0 PDI_DATA, pin 1 PDI_CLK, which never stops: 1.1 MHz at 50 MHz.
//
// The memory is a list of characters of 12 bits. Each starts with a half byte that says what it is:
//   [3] wait for a low before it starts, [2] drive the line, [1] level of the start bit, [0] of the stop bits
//   0101 send, then 8 bits            0111 idle, then ff          0100 break, then 00
//   1011 receive, then room for 8 bits and a state: 8, +2 for a wrong parity bit, +1 for a low stop bit
//   1111 the end: waits for a low on a line that it keeps high
// The parity bit is made and checked here. A received character ends after its first stop bit, so the next one
// may start in place of the second, as real devices are said to do.
module pdi_from_sram #(
    parameter [11:0] DIV = 12'd4  // f_clk/(9*bitrate) - 1, at least 4: the next bit is ready after 11 clocks
) (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address
    output wire [7:0] io_out,  // to the memory: [3:0] data, [4] write, [5] next
    output wire [7:0] io_oeb
);
    localparam [3:0] START = 3, PARITY = 12, STOP1 = 13, STOP2 = 14;  // 4 to 11 are the 8 bits

    wire rst_n = io_in[0];
    wire [3:0] q = io_in[4:1], sample;
    wire heard;

    reg       beat, level;             // a bit is over, as the line was
    reg [3:0] place;                   // of the next bit
    reg       waits, drive, first, stop;
    reg       parity, wrong;           // of the bits so far, and the received one does not fit
    reg [3:0] got;
    reg [3:0] fetch;                   // clocks since the last bit of a character. 0: not now
    reg       load, next, write;
    reg       bit_out;

    // `place` moves once in 45 clocks, so what follows from it has registers of its own.
    reg at_start, at_parity, at_stop1, data, half, over, stored;

    wire receive = waits && !drive;

    always @(posedge clk)
        if (!rst_n) begin
            {beat, waits, parity, wrong, load, next, write} <= 7'd0;
            {at_start, at_parity, at_stop1, data, half, over, stored} <= 7'd0;
            {level, drive, first, stop, bit_out} <= 5'b11111;
            place <= STOP2;  // the first bit ends a character that was never there
            got   <= 4'd0;
            fetch <= 4'd0;
        end else begin
            at_start  <= place == START;
            at_parity <= place == PARITY;
            at_stop1  <= place == STOP1;
            data      <= place[3] ^ place[2];
            half      <= data && place[1:0] == 2'd3;
            over      <= place == STOP2 || (receive && at_stop1);

            beat <= heard;
            if (heard) level <= sample[0];
            if (beat) begin
                if (over) place <= START;
                else if (!(waits && at_start && level)) place <= place + 4'd1;
                parity <= level ^ (parity && !at_start);
                if (at_parity) wrong <= level ^ parity;
                got <= at_stop1 ? {2'b10, wrong, !level} : {got[2:0], level};
            end
            write <= beat && receive && (half || at_stop1);

            // The next character's half byte, after a write has moved the memory to it.
            fetch <= beat && over ? 4'd1 : fetch == 4'd0 ? 4'd0 : fetch + 4'd1;
            load  <= fetch == 4'd7;
            if (load) {waits, drive, first, stop} <= q;
            next  <= load || (beat && !waits && half);

            stored  <= q[~place[1:0]];
            bit_out <= data ? stored : at_start ? first : at_parity ? parity : stop;
        end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`AVR_PDI_PROG), .DIV(DIV), .MAP(`AVR_PDI_MAP)) u_pdi (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({9'd0, drive, bit_out}), .tx_tvalid(1'b1), .tx_tready(),
        .rx_tdata(sample), .rx_tvalid(heard), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {2'b00, next, write, got};
    assign io_oeb = 8'b0000_0000;
endmodule
`default_nettype wire
