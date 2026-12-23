`include "pio_programs.vh"
`default_nettype none
// SPI memory -> CAN 2.0A transmitter. While `go` is high and nothing was acknowledged yet, the
// design reads a frame from address 0 of an SPI memory and sends it, again and again until
// some node acknowledges it. Raise `go` again for the next frame.
//
// Memory image: 5 one bits, SOF (0), 11-bit ID, RTR = 0, IDE = 0, r0 = 0, 4-bit DLC (0 to 8), data.
// The memory leaves MISO high during its command, so ones mean "nothing yet".
//
// The PIOs do SPI and the CAN bit timing. The logic cells do what a PIO cannot: CRC-15, bit
// stuffing, waiting for an idle bus, arbitration, ACK.
//
// X2Y1: TXD, RXD of a CAN transceiver. X2Y2: SCK, MOSI, MISO, CS_n.
// Not done: error frames, extended IDs, hard synchronization to another node's SOF.
module spi_to_can #(
    parameter [11:0] CAN_DIV = 12'd4,  // f_clk/(20*bitrate) - 1: 500 kbit/s at 50 MHz
    // SCK is f_clk/(8*(SPI_DIV+1)). The command and header take 37 bits; slower than 11 CAN
    // bits and we start late after another node's frame. 1 Mbit/s at 40 MHz: CAN_DIV 1, SPI_DIV 0.
    parameter [11:0] SPI_DIV = 12'd1
) (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [1] go
    output wire [7:0] io_out,  // [2] sent, [3] a frame is on the bus
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0];
    wire [3:0] s_data, c_data;
    wire s_valid, c_pull, c_sample;
    wire s_bit = s_data[3];
    wire level = c_data[0];

    // Three header bytes (0, 1, 2 in `idle` too), data, second CRC byte, ACK. The first CRC
    // byte is still DATA, with no bytes left.
    localparam [2:0] DATA = 4, CRC2 = 5, ACK = 6;
    reg idle;
    reg [2:0] state;
    reg [3:0] cnt;    // DLC, then data bytes left
    reg [14:0] crc;   // idle: one 1 for each recessive bit seen on the bus
    reg [2:0] run;    // equal bits in a row minus 1; 4 = stuff now
    reg last;         // the bit on the bus
    reg sent, go, arm;

    reg take;     // the source bit went out: move on
    reg restart;  // reset, or the ACK slot is over, or the bus differs from what we drive
                  // (busy, arbitration lost, bit error)

    // Settled long before they are used, so they are registered to keep the logic between
    // registers at two LUTs. The state moves only in the clocks after a bit was taken or
    // sampled, and the next bit is taken 2 ticks after a sample (needs CAN_DIV >= 1).
    reg tail;      // CRC, its delimiter and the ACK slot, from the shift register
    reg src;       // next bit, before stuffing
    reg idx0;      // last bit of its byte
    reg step;      // the state moves with this bit
    reg hold;      // between frames: no SOF from the memory yet, or not yet 11 recessive bits
    reg ack_slot;  // the delimiter's sample finds bit 7 waiting, the ACK slot's bit 6

    wire stuff = run[2];
    wire tx    = hold || (stuff ? !last : src);
    wire same  = !hold && !stuff && src == last;
    // No stuffing after the CRC delimiter, the last bit of CRC2.
    wire may_stuff = !(state == CRC2 && idx0) && state != ACK;

    // CRC-15, x^15 + x^14 + x^10 + x^8 + x^7 + x^4 + x^3 + 1. In the tail it shifts out and fills
    // with ones, which are the CRC delimiter and the ACK slot.
    wire fb = !idle && !tail && (s_bit ^ crc[14]);

    // Reset: every register gets a fixed value, because the fabric's flip-flops have no start
    // value. `restart` is 1 in reset and clears the state and the CRC a clock later.
    always @(posedge clk) begin
        restart <= !rst_n || (c_sample && (level != last || ack_slot));
        idle <= restart || (idle && !take);
        if (restart) state <= 3'd0;
        else if (take && step) state <= state + 3'd1;

        if (restart || (idle && take)) crc <= 15'd0;
        else if (take || (idle && c_sample))
            crc <= {crc[13:0], idle || tail} ^ (fb ? 15'h4599 : 15'd0);

        if (!rst_n) begin
            cnt <= 4'd0;
            run <= 3'd0;
            last <= 1'b1;
            hold <= 1'b1;
            {take, tail, src, idx0, step, ack_slot} <= 6'd0;
            {sent, go, arm} <= 3'd0;
        end else begin
            take <= c_pull && !hold && !stuff;
            tail <= state[2] && (state != DATA || cnt == 0);
            src  <= tail ? crc[14] : s_bit;
            idx0 <= s_data[2:0] == 0;
            step <= idle || (idx0 && (!state[2] || tail));
            hold <= idle && !(s_valid && !s_bit && crc[10]);
            ack_slot <= state == ACK && !s_data[0];

            if (take && (!state[2] || idx0)) begin
                if (!state[2]) cnt <= {cnt[2:0], s_bit};
                else cnt <= {1'b0, cnt[2] ^ (cnt[1:0] == 0), cnt[1] ^ !cnt[0], !cnt[0]};  // 8 to 0
            end

            if (c_pull) begin
                last <= tx;
                run <= {same && may_stuff && run[1:0] == 2'd3, same && run[1] ^ run[0], same && !run[0]};
            end

            go <= io_in[1];
            arm <= go && !sent;
            sent <= (c_sample && ack_slot && !level) || (sent && go);
        end
    end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`CAN_BIT_PROG), .DIV(CAN_DIV), .MAP(`CAN_BIT_MAP)) u_can (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({10'd0, tx}), .tx_tvalid(1'b1), .tx_tready(c_pull),
        .rx_tdata(c_data), .rx_tvalid(c_sample), .rx_tlast(), .rx_tready(1'b1)
    );
    pio_unit #(.LOC("X2Y2.A"), .PROG(`SPI_STREAM_PROG), .DIV(SPI_DIV), .MAP(`SPI_STREAM_MAP)) u_spi (
        .clk(clk), .rst_n(rst_n), .en(!restart),
        .tx_tdata({8'h03, 3'd0}), .tx_tvalid(arm), .tx_tready(),
        .rx_tdata(s_data), .rx_tvalid(s_valid), .rx_tlast(),
        .rx_tready(take || (idle && s_bit) || restart)
    );
    assign io_out = {4'b0, !idle, sent, 2'b0};
    assign io_oeb = 8'b1111_0011;
endmodule
`default_nettype wire
