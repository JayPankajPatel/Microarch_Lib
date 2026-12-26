`include "pio_programs.vh"
`default_nettype none
// S/PDIF transmitter for 24-bit stereo sound in the chip's own memory, played round and round: 64 frames,
// 1.33 ms at 48 kHz. Drawn blind (../../../blind_draw/README.md). Load it with the memory given to the
// design (memory_settings() in blocks/pio/sw/snapshot.py) after filling it (spdif_image() in
// blocks/pio/sw/spdif.py).
//
// The clock sets the sampling frequency: 1024 clocks are a frame, so 48 kHz needs 49.152 MHz.
//
// X2Y1 pin 0: the line, logic level. A subframe is 32 bits, 64 levels, 8 words for the PIO: the preamble,
// six times 4 bits of the sample, and V, U, C, P. The parity bit makes the number of ones even, so every
// preamble starts from a low line, and `par` is both the parity so far and the level of the line.
//
// Not done: user data (U = 0), and any other sampling frequency or word length in the channel status.
module spdif_from_sram (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address
    output wire [7:0] io_out,  // [0] a block starts, [1] right channel; to the memory: [5] next, [7] rewind
    output wire [7:0] io_oeb
);
    // Channel status, bit 0 first (IEC 60958-3, consumer, mode 0): 2 = no copyright asserted,
    // 27:24 = 48 kHz, 29:28 = clock within 1000 ppm, 35:32 = 24-bit samples.
    localparam [191:0] STATUS = 192'd1 << 2 | 192'd1 << 25 | 192'hB << 32;

    wire rst_n = io_in[0];
    wire pull;

    reg       take;   // the PIO took a word. A flip-flop: `pull` leaves the PIO late, also in the reset
    reg [2:0] step;   // the word that goes out next: 0 the preamble, 7 V, U, C and P
    reg       right;
    reg [5:0] frame;  // with `part` 192 to a block. The sound repeats every 64.
    reg [1:0] part;
    reg       par;
    // These follow one after the other, long before the PIO takes the next word 64 clocks later. Registers
    // everywhere keep the logic between two of them at two lookup tables, mostly.
    reg       turn;   // the frame is over
    reg       data;   // not the preamble
    reg       later;  // not the first frame of a block
    reg       status;
    reg [3:0] nib;    // [0] first. 0 during the preamble
    reg       ones;   // an odd number of them in nib
    reg [7:0] levels;
    reg       next, stay;

    // Biphase mark: the level changes before every bit, and in the middle of a one.
    wire two  = par ^ nib[0] ^ nib[1];
    wire four = two ^ nib[2] ^ nib[3];
    wire [7:0] coded = {
        four, data ? two ^ nib[2] : !right && later,
        data ? !(two ^ nib[2]) : right, data ? !two : !right && !later,
        two, !data || (par ^ nib[0]),
        !(par ^ nib[0]), !par
    };

    always @(posedge clk)
        if (!rst_n) begin
            {step, right, frame, part, par} <= 13'd0;
            {take, turn, data, later, status, nib, ones, levels} <= 18'd0;  // a clock later the first word is ready
            {next, stay} <= 2'd0;
        end else begin
            take <= pull;
            if (take) begin
                step <= step + 3'd1;
                par  <= par ^ ones;
                if (step == 3'd7) right <= !right;
            end
            turn <= take && step == 3'd7 && right;
            if (turn) begin
                frame <= frame + 6'd1;
                if (&frame) part <= {part[0], !(|part)};
            end
            data   <= step != 3'd0;
            later  <= {part, frame} != 8'd0;
            status <= STATUS[{part, frame}];
            nib    <= step == 3'd0 ? 4'd0 : step == 3'd7 ? {par ^ status, status, 2'b00} : io_in[4:1];
            ones   <= ^nib;
            levels <= coded;
            next   <= take && step != 3'd0 && step != 3'd7;
            stay   <= !(take && step == 3'd6 && right && &frame);
        end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`SPDIF_TX_PROG), .MAP(`SPDIF_TX_MAP)) u_line (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({3'd0, levels}), .tx_tvalid(1'b1), .tx_tready(pull),
        .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {!stay, 1'b0, next, 3'b000, right, !later};
    assign io_oeb = 8'b0000_0000;
endmodule
`default_nettype wire
