`include "pio_programs.vh"
`default_nettype none
// CAN 2.0A transmitter for eight frames in the chip's own memory, chosen over a UART. Load it with the
// memory given to the design (memory_settings() in blocks/pio/sw/snapshot.py, ADR 0043) after filling it
// (can_image() in blocks/pio/sw/can_slots.py).
//
// The character "0" to "7" sends that frame, again and again until some node acknowledges it. The next
// one may be sent whenever RTS_n is low: one waits in the PIO while the first one's frame is on the bus.
//
// The transmitter is that of spi_to_can.v, where the second PIO reads the frame from an SPI memory. Here
// it is free for the UART, and two of its pins are not used.
//
// X2Y1: TXD, RXD of a CAN transceiver. X2Y2 pin 0: UART in, 8N1; pin 1: RTS_n, for the host's CTS.
// Not done: error frames, extended IDs, hard synchronization to another node's SOF.
module can_from_sram #(
    parameter [11:0] CAN_DIV = 12'd4,   // f_clk/(20*bitrate) - 1: 500 kbit/s at 50 MHz
    parameter [11:0] UART_DIV = 12'd53  // f_clk/(8*baud) - 1: 115200 baud at 50 MHz
) (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address
    output wire [7:0] io_out,  // to the memory: [3:0] address, [5] next, [6] set address
                               // [3] is also high while a request waits, [6] low during a frame
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0];
    wire [3:0] q = io_in[4:1];
    wire [3:0] c_data, char;
    wire c_pull, c_sample, waiting, char_last;
    wire level = c_data[0];

    // Three header bytes (0, 1, 2 in `idle` too), data, second CRC byte, ACK. The first CRC
    // byte is still DATA, with no bytes left.
    localparam [2:0] DATA = 4, CRC2 = 5, ACK = 6;
    reg idle;
    reg [2:0] state;
    reg [2:0] place;  // of the bit in its byte, 7 first; the SOF is at 2
    reg [3:0] cnt;    // DLC, then data bytes left
    reg [14:0] crc;   // idle: one 1 for each recessive bit seen on the bus
    reg [2:0] run;    // equal bits in a row minus 1; 4 = stuff now
    reg last;         // the bit on the bus
    reg arm;          // a request, seen when the bit before went out. The memory shows its frame 5 clocks
                      // later. Seen at the sample instead, that is too late at 1 Mbit/s.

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
    reg hold;      // between frames: no request, or not yet 11 recessive bits
    reg ack_slot;  // the delimiter's sample finds bit 7 waiting, the ACK slot's bit 6

    wire stuff = run[2];
    wire tx    = hold || (stuff ? !last : src);
    wire same  = !hold && !stuff && src == last;
    // No stuffing after the CRC delimiter, the last bit of CRC2.
    wire may_stuff = !(state == CRC2 && idx0) && state != ACK;

    // CRC-15, x^15 + x^14 + x^10 + x^8 + x^7 + x^4 + x^3 + 1. In the tail it shifts out and fills
    // with ones, which are the CRC delimiter and the ACK slot. There `src` is crc[14] itself.
    wire fb = !idle && (src ^ crc[14]);

    // Reset: every register gets a fixed value, because the fabric's flip-flops have no start
    // value. `restart` is 1 in reset and clears the state and the CRC a clock later.
    always @(posedge clk) begin
        restart <= !rst_n || (c_sample && (level != last || ack_slot));
        idle <= restart || (idle && !take);
        // Eight cells share one enable and one reset. These two count without an enable, or the design
        // would need more groups than there are.
        if (restart) begin
            state <= 3'd0;
            place <= 3'd2;
        end else begin
            state <= state + {2'd0, take && step};
            place <= place - {2'd0, take};
        end

        if (restart || (idle && take)) crc <= 15'd0;
        else if (take || (idle && c_sample))
            crc <= {crc[13:0], idle || tail} ^ (fb ? 15'h4599 : 15'd0);

        if (!rst_n) begin
            cnt <= 4'd0;
            run <= 3'd0;
            last <= 1'b1;
            hold <= 1'b1;
            {take, tail, src, idx0, step, ack_slot, arm} <= 7'd0;
        end else begin
            take <= c_pull && !hold && !stuff;
            tail <= state[2] && (state != DATA || cnt == 0);
            src  <= tail ? crc[14] : q[place[1:0]];
            idx0 <= place == 0;
            step <= idle || (idx0 && (!state[2] || tail));
            hold <= idle && !(arm && crc[10]);
            ack_slot <= state == ACK && !place[0];
            arm <= (c_pull && waiting) || (!c_pull && arm);

            if (take && (!state[2] || idx0)) begin
                if (!state[2]) cnt <= {cnt[2:0], src};
                else cnt <= {1'b0, cnt[2] ^ (cnt[1:0] == 0), cnt[1] ^ !cnt[0], !cnt[0]};  // 8 to 0
            end

            if (c_pull) begin
                last <= tx;
                run <= {same && may_stuff && run[1:0] == 2'd3, same && run[1] ^ run[0], same && !run[0]};
            end

        end
    end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`CAN_BIT_PROG), .DIV(CAN_DIV), .MAP(`CAN_BIT_MAP)) u_can (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({10'd0, tx}), .tx_tvalid(1'b1), .tx_tready(c_pull),
        .rx_tdata(c_data), .rx_tvalid(c_sample), .rx_tlast(), .rx_tready(1'b1)
    );
    // The low half of the character stays here until its frame was acknowledged, so it needs no
    // registers. The high half is dropped.
    pio_unit #(.LOC("X2Y2.A"), .PROG(`UART_RX_RTS_PROG), .DIV(UART_DIV), .MAP(`UART_RX_RTS_MAP)) u_uart (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(),
        .rx_tdata(char), .rx_tvalid(waiting), .rx_tlast(char_last),
        .rx_tready(char_last || (c_sample && ack_slot && !level))
    );

    // Between frames the address is set in every clock: 4 bits, twice or more, make {1, n, 1, n}. So a
    // frame that has to be repeated is found again without a register for its address.
    assign io_out = {1'b0, idle, take && place[1:0] == 0, 1'b0, waiting, char[2:0]};
    assign io_oeb = 8'b0000_0000;
endmodule
`default_nettype wire
