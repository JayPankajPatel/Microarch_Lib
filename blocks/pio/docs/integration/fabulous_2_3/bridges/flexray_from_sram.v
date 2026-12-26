`include "pio_programs.vh"
`default_nettype none
// FlexRay transmitter, channel A, for a list of frames in the chip's own memory, sent again and again.
// Drawn blind (../../../blind_draw/README.md). Load it with the memory given to the design
// (memory_settings() in blocks/pio/sw/snapshot.py) after filling it (flexray_image() in
// blocks/pio/sw/flexray.py).
//
// The clock sets the bit rate: 4 clocks are a bit, so 10 Mbit/s needs 40 MHz.
//
// X2Y1, to a bus driver: pin 0 TxD, pin 1 TxEN (low during a frame; released until the chip is loaded).
// Everything on the line is a word of 10 bits, 2 fixed ones and a byte:
//   start     0 0 00000001   TSS of 9 low bits, FSS
//   a byte    1 0 dddddddd   BSS, then header, payload or frame CRC
//   end       0 1 11111111   FES, idle from its third bit on
//   idle      1 1 11111111   with the end's 8 more than the 11 idle bits a frame needs before it
// The memory has the header, its CRC and the payload; the frame CRC is made here. (The specification has the
// host calculate the header CRC: 2.1A, 4.2.8.) A half byte in front of every 2 bytes after the first one
// says whether they are data, so nothing has to be counted.
//
// Not done: slots at fixed times and everything else that needs the cluster's clock (startup,
// synchronization), the dynamic segment's trailing sequence, channel B, receiving.
module flexray_from_sram (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address
    output wire [7:0] io_out,  // to the memory: [5] next, [7] rewind
    output wire [7:0] io_oeb
);
    localparam [2:0] IDLE = 0, START = 1, SECOND = 2, FIRST = 3, CRC1 = 4, END = 7;

    wire rst_n = io_in[0];
    wire [3:0] q = io_in[4:1];
    wire pull;

    reg        take;   // the PIO took a bit, every 4 clocks. A flip-flop: `pull` leaves the PIO late
    reg [2:0]  word;   // a frame's first byte is a SECOND, then come pairs
    reg [3:0]  place;  // of the bit in its word: 6 and 7 the fixed ones, 8 to 15 the byte
    reg        last;   // place is 15
    reg        step;   // the last bit was taken. A clock later than `take`: only then q has the mark
    reg        txd, txen_n;
    reg        stored; // the memory's bit
    reg [23:0] crc;
    reg        fresh;  // the CRC starts
    reg        next, rewind;

    wire data = place[3];
    wire fb   = txd ^ crc[23];  // 0 while the CRC itself is sent
    // Bits of the byte that are neither data nor CRC.
    wire level = word == IDLE || word == END || (word == START && last);
    wire fixed = word == IDLE || (word == END ? place[0] : word != START && !place[0]);

    always @(posedge clk)
        if (!rst_n) begin
            {take, last, step, stored, next} <= 5'd0;
            word  <= IDLE;
            place <= 4'd6;
            {txd, txen_n, fresh, rewind} <= 4'b1111;
        end else begin
            take   <= pull;
            last   <= &place;
            step   <= take && last;
            fresh  <= word == START;
            if (take) place <= &place ? 4'd6 : place + 4'd1;
            if (step)
                case (word)
                    IDLE:    word <= q[3] ? IDLE : START;  // the end of the list
                    SECOND:  word <= q[3] ? FIRST : CRC1;
                    FIRST:   word <= SECOND;
                    default: word <= word + 3'd1;
                endcase

            // The bit after the one that was taken.
            stored <= word[1] && q[~place[1:0]];
            txd    <= data ? level || (word[2] ? crc[23] : stored) : fixed;
            txen_n <= word == IDLE || (word == END && data);

            // A half byte is over, or the mark in front of these words.
            next   <= take && place[1:0] == 2'd2 && (data ? word[2:1] == 2'b01 : word == FIRST || word == CRC1);
            rewind <= step && word == IDLE && q[3];
        end

    // The fixed bits stay out of the CRC.
    always @(posedge clk)
        if (fresh) crc <= 24'hFEDCBA;
        else if (take && data) crc <= {crc[22:0], 1'b0} ^ (fb ? 24'h5D6DCB : 24'd0);

    pio_unit #(.LOC("X2Y1.A"), .PROG(`FLEXRAY_TX_PROG), .MAP(`FLEXRAY_TX_MAP)) u_line (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({9'd0, txen_n, txd}), .tx_tvalid(1'b1),
        .tx_tready(pull), .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {rewind, 1'b0, next, 5'b00000};
    assign io_oeb = 8'b0000_0000;
endmodule
`default_nettype wire
