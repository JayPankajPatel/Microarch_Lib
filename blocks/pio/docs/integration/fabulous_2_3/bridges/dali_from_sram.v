`include "pio_programs.vh"
`default_nettype none
// DALI controller for a list of commands in the chip's own memory: it sends each one, waits for a lamp's
// answer and writes it behind the command. Drawn blind (../../../blind_draw/README.md). Load it with the
// memory given to the design (memory_settings() in blocks/pio/sw/snapshot.py) after filling it (dali_image()
// in blocks/pio/sw/dali.py), then read the memory back (answers() there).
//
// A word of the memory: 8, address byte, data byte, answer byte, beats. Beats are 10 for a whole answer, 0 for
// none. A word that starts with a 0 ends the list.
//
// To a DALI bus interface, a high level is the idle bus: X2Y1 pin 0 sends, X2Y2 pin 0 receives. The sender's
// PIO is the clock of it all: it takes a bit every 833 us, and `slot` counts them, 52 to a command.
//
//   12 to 14   idle; at 14 the list goes on or ends
//   15         start bit
//   16 to 31   address and data
//   32 to 63   idle for 26.7 ms: an answer may start 1.6 to 12.7 ms after the command, and at 60 to 62 it goes
//              into the memory
//
// Not done: commands of 24 bits, other controllers on the same bus.
module dali_from_sram #(
    parameter [11:0] TX_DIV = 12'd2603,  // f_clk/19200 - 1, at 50 MHz
    parameter [11:0] RX_DIV = 12'd1301   // f_clk/38400 - 1
) (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address
    output wire [7:0] io_out,  // to the memory: [3:0] data, [4] write, [5] next
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0];
    wire [3:0] q = io_in[4:1], level;
    wire pull, middle, beat;

    reg       take;    // the PIO took a bit
    reg [5:0] slot;    // of the bit that it takes next
    reg       half2;   // the bit on the bus is in its second half
    reg [1:0] halves;  // the next bit's levels, [0] first
    reg       hear;    // the receiver runs
    reg [7:0] answer;
    reg [3:0] beats;   // heard so far: the start, 8 bits, the stop condition. Stays at 15
    reg       next, write;

    // `slot` moves every 41,000 clocks and `beats` at most every 27,000, so what follows from them has a
    // register of its own: one lookup table deep, mostly.
    reg start, send, wrap, ends, advance, store, open, late, clear, some, full, eight;

    always @(posedge clk)
        if (!rst_n) begin
            {take, half2, hear, next, write} <= 5'd0;
            {start, send, wrap, ends, advance, store, open, late, clear, some, full, eight} <= 12'd0;
            slot   <= 6'd0;
            halves <= 2'b11;
            answer <= 8'd0;
            beats  <= 4'd0;
        end else begin
            start   <= slot == 6'd15;
            send    <= slot[5:4] == 2'b01;  // address and data
            wrap    <= slot == 6'd63;
            ends    <= slot == 6'd14 && !q[3];
            advance <= (slot == 6'd14 && q[3]) || (send && slot[1:0] == 2'd3);
            store   <= slot[5:2] == 4'd15 && slot[1:0] != 2'd3;  // 60 to 62
            open    <= slot[5:4] == 2'b10 && slot[3:0] >= 4'd3;  // 35 to 47: the bit on the bus is the one before
            late    <= slot == 6'd48;
            clear   <= start;

            take  <= pull;
            half2 <= !take && (middle || half2);
            if (take && !ends) slot <= wrap ? 6'd12 : slot + 6'd1;
            // A 1 rises in its middle, a 0 falls, and the idle bus is high.
            halves[1] <= !send || q[~slot[1:0]];
            halves[0] <= !start && (!send || !q[~slot[1:0]]);
            next  <= take && advance;
            write <= take && store;

            // The end is in the middle of a bit, because the receiver tells of a start 0.1 ms late.
            hear  <= open || (late && !half2) || some;

            some  <= beats != 4'd0;
            full  <= beats == 4'd15;
            eight <= beats >= 4'd1 && beats <= 4'd8;
            if (clear) begin
                answer <= 8'd0;
                beats  <= 4'd0;
            end else begin
                if (beat && !full) beats <= beats + 4'd1;
                if (write) answer <= {answer[3:0], beats};
                else if (beat && eight) answer <= {answer[6:0], !level[0]};
            end
        end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`DALI_TX_PROG), .DIV(TX_DIV), .MAP(`DALI_TX_MAP)) u_tx (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({9'd0, halves}), .tx_tvalid(1'b1), .tx_tready(pull),
        .rx_tdata(), .rx_tvalid(middle), .rx_tlast(), .rx_tready(1'b1)
    );
    // Reset between answers, so it neither hears the chip's own command nor stays in the middle of a broken answer.
    pio_unit #(.LOC("X2Y2.A"), .PROG(`DALI_RX_PROG), .DIV(RX_DIV), .MAP(`DALI_RX_MAP)) u_rx (
        .clk(clk), .rst_n(rst_n && hear), .en(1'b1), .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(),
        .rx_tdata(level), .rx_tvalid(beat), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {2'b00, next, write, answer[7:4]};
    assign io_oeb = 8'b0000_0000;
endmodule
`default_nettype wire
