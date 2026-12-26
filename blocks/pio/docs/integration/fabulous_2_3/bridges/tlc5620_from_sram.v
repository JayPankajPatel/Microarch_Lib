`include "pio_programs.vh"
`default_nettype none
// Plays waveforms on the four outputs of TI's converter TLC5620, from a list in the chip's own memory, again
// and again. Drawn blind (../../../blind_draw/README.md). Load it with the memory given to the design
// (memory_settings() in blocks/pio/sw/snapshot.py) after filling it (tlc5620_image() in
// blocks/pio/sw/tlc5620.py).
//
// X2Y1: pin 0 DATA, 1 CLK, 2 LOAD, 3 LDAC. The PIO has all the timing and needs the same time for every setting
// of a kind, so the list's length sets the frequency: 55 ticks a setting, 59 with an update,
// 14.3 and 15.3 us at 50 MHz.
//
// A word of the memory: 1, update, 0, 0, the 11 bits for the converter, 0. A word that starts with 0 is the end.
module tlc5620_from_sram #(
    parameter [11:0] DIV = 12'd12  // f_clk/4 MHz - 1, rounded up: 0.96 MHz at 50 MHz, the converter takes 1
) (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address
    output wire [7:0] io_out,  // to the memory: [5] next, [7] rewind
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0];
    wire [3:0] q = io_in[4:1];
    wire pull;

    reg [2:0]  wait_q;  // the memory needs 4 clocks after `next`
    reg [1:0]  part;    // of the word: 0 the mark, 1 to 3 the bits
    reg        got;     // q is taken in this clock
    reg        ready;   // the setting is here
    reg        second;  // its bits went out, `update` is next
    reg        take;    // the PIO took a word
    reg        update;
    reg [11:0] bits;
    reg        next, rewind;

    wire over = got && part == 2'd0 && !q[3];

    always @(posedge clk)
        if (!rst_n) begin
            {wait_q, part} <= 5'd0;
            {got, ready, second, take, update, next, rewind} <= 7'd0;
            bits <= 12'd0;
        end else begin
            take   <= pull && ready;
            wait_q <= ready ? 3'd0 : wait_q + 3'd1;
            got    <= wait_q == 3'd6;
            next   <= got && !over;
            rewind <= over;
            if (got) begin
                bits <= {bits[7:0], q};
                if (!over) part <= part + 2'd1;
                if (part == 2'd0) update <= q[2];
            end
            if (take) second <= !second;
            ready <= (got && part == 2'd3) || (ready && !(take && second));
        end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`TLC5620_PROG), .DIV(DIV), .MAP(`TLC5620_MAP)) u_dac (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({second ? update : bits[11], bits[10:1]}), .tx_tvalid(ready),
        .tx_tready(pull), .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {rewind, 1'b0, next, 5'b00000};
    assign io_oeb = 8'b0000_0000;
endmodule
`default_nettype wire
