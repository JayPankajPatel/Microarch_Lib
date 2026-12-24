`default_nettype none
// Corrupts one chosen bit of an SPI write while it passes. Cut the MOSI wire and put the chip
// in it; SCK and CS_n are only listened to. No PIO is used.
//
// The data path is one lookup table from pin to pin, with no flip-flop: 13.1 ns at the slow
// corner, plus the pads. The clocked logic only decides ahead of time which bit is hit, 2 to 3
// clocks after the rising edge before that bit. Use SCK up to clk/6 (8 MHz) to hit a bit;
// disarmed, up to about 20 MHz passes.
module spi_fault #(
    parameter [7:0] COMMAND = 8'h02,  // the bursts to touch: writes of an SPI memory
    parameter [4:0] TARGET = 5'd16  // the bit to hit, 8 to 31: here the first after an 8-bit address
) (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [1] arm, [2] SCK, [3] MOSI in, [4] CS_n,
                               // [5] what to do: 0 invert the bit, 1 force it low
    output wire [7:0] io_out,  // [2] MOSI through flip-flops, to compare, [3] MOSI out, [4] hit
    output wire [7:0] io_oeb
);
    wire mosi = io_in[3];
    reg [2:0] sck;
    reg [2:0] data;
    reg [1:0] cs_n;
    reg [4:0] n;  // bits seen in this burst
    reg match;  // no wrong command bit so far, and the bit not hit yet
    reg hit;

    wire rise = sck[1] && !sck[2];
    always @(posedge clk) begin
        if (!io_in[0]) begin
            sck  <= 3'b000;
            data <= 3'b000;
            cs_n <= 2'b11;
        end else begin
            sck  <= {sck[1:0], io_in[2]};
            data <= {data[1:0], mosi};
            cs_n <= {cs_n[0], io_in[4]};
        end
        if (!io_in[0] || cs_n[1]) begin
            n <= 5'd0;
            match <= 1'b1;
            hit <= 1'b0;
        end else if (rise) begin
            n <= n + 5'd1;
            if (n[4:3] == 2'd0 ? data[1] != COMMAND[~n[2:0]] : n == TARGET) match <= 1'b0;
            hit <= io_in[1] && match && n == TARGET - 5'd1;
        end
    end

    assign io_out = {3'b0, hit, hit ? !mosi && !io_in[5] : mosi, data[2], 2'b0};
    assign io_oeb = 8'b1110_0011;
endmodule
`default_nettype wire
