`default_nettype none
// Loads the fabric's bitstream over SPI (mode 0, MSB first, 32-bit words, SCK <=
// clk/4). Word format is FABulous's: FAB0FAB1, then per frame an address word and
// one word per row (last row first), then an address word with bit 20 set.
// That last word raises `done`, and the loader ignores the pins until rst_n. Its low bits
// say who uses the recorder's memory and how (ADR 0043). In place of the header, FAB0FABD asks for
// that memory and FAB0FABE fills it: up to 256 words of 16 bits from address 0. Both last until CS_n rises.
// The recorder counts those words and collects their bits itself.
//
// Every register takes its bits one by one, straight from the pin: the registers sit at the far ends of
// the chip, and a bus from one common shift register would not fit above the fabric (ADR 0043).
module spi_cfg #(
    parameter integer ROWS = 2,
    parameter integer COLS = 6,
    parameter integer FAR = 4  // columns from here on get their frame bits from a copy beside them
) (
    input  wire               clk,
    input  wire               rst_n,   // synchronous
    input  wire               cs_n, sck, mosi,
    output wire               done,
    output wire               synced,  // header seen
    output wire               dump,    // for one clock: send the recorder's memory
    output wire               tick,    // for one clock: a bit was taken from the pins
    output wire               idle,    // CS_n is high
    output wire [18:0]        settings,  // valid while done
    output wire               fill,      // FAB0FABE was the last command; CS_n has not risen yet
    output wire               fill_we,   // for one clock: 16 more bits are in
    output wire               host_bit,  // valid with tick
    output wire [ROWS*32-1:0] frame_data,
    output wire [COLS*20-1:0] frame_strobe
);
    localparam [1:0] HEADER = 2'd0, ADDR = 2'd1, DATA = 2'd2, DONE = 2'd3;
    localparam integer RW = $clog2(ROWS + 1);

    typedef struct packed {
        logic [1:0]    state;
        logic [RW-1:0] row;       // rows left in this frame
        logic [4:0]    bits;
        logic          word;      // the last bit of a word is in
        logic          half;      // half a word is in
        logic          fill;
        logic [1:0]    strobe;    // frame strobe is two clocks long, one clock
        logic          fire;      // after the last row's data has settled
    } ctrl_t;
    ctrl_t r, rin;

    // Sampled pins: [1] is safe to use, [2] is one clock older.
    logic [2:0] sck_s;
    logic [1:0] cs_s, mosi_s;
    logic        last;    // the last bit; it moves on with the next one, or at the end of the word
    logic [31:0] addr;    // header or address word
    logic [19:0] far_n;   // the inverse of addr[19:0]: synthesis would merge an equal copy
    logic [31:0] data [ROWS];
    wire bit_in = !cs_s[1] && sck_s[1] && !sck_s[2] && r.state != DONE;
    // The first bit of a word waits, so a finished word stands still until the frame is written.
    wire shift = r.word || (bit_in && r.bits != '0);
    wire [31:0] now = {addr[30:0], last};  // the whole word, while r.word is high

    always_comb begin
        rin = r;
        rin.word = 1'b0;
        rin.half = 1'b0;
        rin.fire = 1'b0;
        rin.strobe = {r.strobe[0], r.fire};
        if (cs_s[1]) rin.bits = '0;
        else if (bit_in) begin
            rin.bits = r.bits + 5'd1;
            rin.word = (r.bits == 5'd31);
            rin.half = (r.bits[3:0] == 4'd15);
        end
        if (r.fill) begin  // all is data, also what looks like a command
            if (cs_s[1]) rin.fill = 1'b0;
        end else if (r.word) begin
            unique case (r.state)
                HEADER: begin
                    if (now == 32'hFAB0_FAB1) rin.state = ADDR;
                    if (now == 32'hFAB0_FABE) rin.fill = 1'b1;
                end
                ADDR: begin
                    rin.state = now[20] ? DONE : DATA;
                    rin.row = RW'(ROWS);
                end
                DATA: begin
                    rin.row = r.row - 1'b1;
                    if (r.row == RW'(1)) begin
                        rin.fire = 1'b1;
                        rin.state = ADDR;
                    end
                end
                default: ;
            endcase
        end
    end

    spi_cfg_state state (.clk(clk), .rst_n(rst_n), .d(rin), .q(r));

    // No reset: only used once the control above says they are valid.
    always_ff @(posedge clk) begin
        sck_s <= {sck_s[1:0], sck};
        cs_s <= {cs_s[0], cs_n};
        mosi_s <= {mosi_s[0], mosi};
        if (bit_in) last <= mosi_s[1];
        if (shift && r.state != DATA) begin
            addr <= now;
            far_n <= {far_n[18:0], !last};
        end
        for (int i = 0; i < ROWS; i++)
            if (shift && r.state == DATA && r.row == RW'(i + 1)) data[i] <= {data[i][30:0], last};
    end

    assign done = (r.state == DONE);
    assign synced = (r.state != HEADER);
    assign dump = r.word && r.state == HEADER && !r.fill && now == 32'hFAB0_FABD;
    assign tick = bit_in;
    assign idle = cs_s[1];
    assign settings = addr[18:0];
    assign fill = r.fill;
    assign fill_we = r.fill && r.half;
    assign host_bit = mosi_s[1];
    for (genvar i = 0; i < ROWS; i++) begin : gen_row
        assign frame_data[i*32+:32] = data[i];
    end
    for (genvar c = 0; c < COLS; c++) begin : gen_col
        wire on = (|r.strobe) && addr[31:27] == 5'(c);
        assign frame_strobe[c*20+:20] = {20{on}} & (c < FAR ? addr[19:0] : ~far_n);
    end
    wire _unused = &{1'b0, addr[26:20]};
    if ($bits(r) != 15) $error("spi_cfg_state has 15 bits, ctrl_t needs another number for this ROWS");
endmodule

// The state's registers. Synthesis keeps this module, so their reset stays a gate right in front of
// them. Mixed into the logic, it clears a counter's bit b as (b & 0) | (!b & 0) or worse, as !(b | !b): right on
// the chip, but a simulation that starts with unknown values never gets rid of them (ADR 0043).
/* verilator lint_off DECLFILENAME */
(* keep_hierarchy *)
module spi_cfg_state (  // 15 bits: ctrl_t for 2 rows. No parameter: LibreLane takes the name Yosys makes of one for an unmapped cell
    input  wire        clk,
    input  wire        rst_n,  // synchronous
    input  wire [14:0] d,
    output reg  [14:0] q
);
    always @(posedge clk)
        if (!rst_n) q <= '0;
        else q <= d;
endmodule
`default_nettype wire
