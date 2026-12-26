`include "pio_programs.vh"
`default_nettype none
// 10BASE-T Ethernet transmitter for whole frames in the chip's own memory, sent again and again, with link
// pulses between them. Load it with the memory given to the design (memory_settings() in
// blocks/pio/sw/snapshot.py) after filling it (ethernet_image() in blocks/pio/sw/ethernet.py).
//
// The clock sets the bit rate: 4 clocks are a bit, so 10 Mbit/s needs 40 MHz.
//
// X2Y1: pin 0 TD+, pin 1 TD-, to a transformer. X2Y2 is a timer, 13.3 ms, and uses no pin.
//
// The memory is a list of blocks: 32 bits in the order of the line, then a mark for what comes after them,
//   [3] the next kind of block, [2] wait for the timer, [1] back to the start of the list.
// The kinds come round in this order:
//   silence    1 = TD+ high for the whole bit, 0 = no signal. The end of a frame and link pulses, too.
//   preamble   Manchester code: a 1 rises in its middle, a 0 falls
//   data       the same, and the bits go into the checksum
//   checksum   32 bits made here. The ones in the memory are not looked at
//
// Not done: receiving, so there is no reaction to a collision or to a missing link: full duplex only.
module ethernet_from_sram (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address
    output wire [7:0] io_out,  // to the memory: [5] next, [7] rewind
    output wire [7:0] io_oeb
);
    localparam [1:0] SILENCE = 2'b11, CHECKSUM = 2'b01;  // then preamble 10, data 00: one bit changes each time

    wire rst_n = io_in[0];
    wire [3:0] q = io_in[4:1];
    wire pull, beat;

    reg        take;    // the PIO took a bit, every 4 clocks
    reg [4:0]  place;   // of the next bit in its block
    reg [1:0]  kind;
    reg [3:0]  bits;    // of the memory, [3] is next
    reg [31:0] crc;     // [31] is next. All ones outside of data and checksum
    reg        plus1, minus1, plus2, minus2;  // the next bit's levels in both halves
    reg        late;    // place is 28 to 31
    reg        mark;    // q has the mark
    reg        advance;
    reg        go;      // not waiting for the timer
    reg        next, rewind;

    wire last  = &place[1:0];  // of 4 bits
    wire turn  = take && advance && late && last;
    wire value = kind == CHECKSUM ? !crc[31] : bits[3];
    wire fb    = kind != CHECKSUM && (plus2 ^ crc[31]);

    always @(posedge clk)
        if (!rst_n) begin
            {take, late, mark, advance, next, go, rewind} <= 7'b0000011;
            {plus1, minus1, plus2, minus2} <= 4'd0;
            place <= 5'd31;  // the first bit is the end of a block that was never there
            kind  <= SILENCE;
            bits  <= 4'd0;
        end else begin
            take <= pull && go;
            if (take) begin
                place <= place + 5'd1;
                bits  <= last ? q : {bits[2:0], 1'b0};
            end
            // Seen a clock after `place`, and used 3 clocks after that.
            late <= &place[4:2];
            mark <= take && late && place[1:0] == 2'd1;
            // Eight cells share one enable and one reset. These three hold without an enable, written so that Yosys
            // does not find one, or the design would need more groups than there are.
            advance <= (mark && q[3]) || (!mark && advance);
            go      <= (mark && !q[2]) || (!mark && (go || beat));
            kind    <= kind ^ {turn && (kind[1] ^ kind[0]), turn && !(kind[1] ^ kind[0])};
            next   <= (take && last) || (mark && !q[1]);
            rewind <= mark && q[1];

            plus1  <= kind == SILENCE ? value : !value;
            minus1 <= kind != SILENCE && value;
            plus2  <= value;
            minus2 <= kind != SILENCE && !value;
        end

    // The reset makes `kind` SILENCE, and that gives every bit of `crc` its value with the first bit on the line.
    always @(posedge clk)
        if (take) begin
            if (kind[1]) crc <= 32'hFFFF_FFFF;
            else crc <= {crc[30:0], 1'b0} ^ (fb ? 32'h04C1_1DB7 : 32'd0);
        end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`ETHERNET_TX_PROG), .MAP(`ETHERNET_TX_MAP)) u_line (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({7'd0, minus2, plus2, minus1, plus1}), .tx_tvalid(go),
        .tx_tready(pull), .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    pio_unit #(.LOC("X2Y2.A"), .PROG(`ETHERNET_TIMER_PROG), .DIV(12'd4095), .MAP(`ETHERNET_TIMER_MAP)) u_timer (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(),
        .rx_tdata(), .rx_tvalid(beat), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {rewind, 1'b0, next, 5'b00000};
    assign io_oeb = 8'b0000_0000;
endmodule
`default_nettype wire
