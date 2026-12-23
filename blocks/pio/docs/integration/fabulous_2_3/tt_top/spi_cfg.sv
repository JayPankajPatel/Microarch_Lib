`default_nettype none
// Loads the fabric's bitstream over SPI (mode 0, MSB first, 32-bit words, SCK <=
// clk/4). Word format is FABulous's: FAB0FAB1, then per frame an address word and
// one word per row (last row first), then an address word with bit 20 set.
// That last word raises `done`, and the loader ignores the pins until rst_n. Its low bits
// are settings for the recorder. FAB0FABD in place of the header asks for its memory,
// until CS_n rises.
module spi_cfg #(
    parameter integer ROWS = 2,
    parameter integer COLS = 6
) (
    input  wire               clk,
    input  wire               rst_n,   // synchronous
    input  wire               cs_n, sck, mosi,
    output wire               done,
    output wire               synced,  // header seen
    output wire               dump,    // for one clock: send the recorder's memory
    output wire               tick,    // for one clock: a bit was taken from the pins
    output wire               idle,    // CS_n is high
    output wire [8:0]         settings,  // valid while done
    output wire [ROWS*32-1:0] frame_data,
    output wire [COLS*20-1:0] frame_strobe
);
    localparam [1:0] HEADER = 2'd0, ADDR = 2'd1, DATA = 2'd2, DONE = 2'd3;
    localparam integer RW = $clog2(ROWS + 1);

    typedef struct packed {
        logic [1:0]    state;
        logic [RW-1:0] row;       // rows left in this frame
        logic [4:0]    bits;
        logic          word;      // sh holds a full word
        logic [1:0]    strobe;    // frame strobe is two clocks long, one clock
        logic          fire;      // after the last row's data has settled
    } ctrl_t;
    ctrl_t r, rin;

    // Sampled pins: [1] is safe to use, [2] is one clock older.
    logic [2:0] sck_s;
    logic [1:0] cs_s, mosi_s;
    logic [31:0] sh, addr;
    logic [31:0] data [ROWS];
    wire bit_in = !cs_s[1] && sck_s[1] && !sck_s[2] && r.state != DONE;

    always_comb begin
        rin = r;
        rin.word = 1'b0;
        rin.fire = 1'b0;
        rin.strobe = {r.strobe[0], r.fire};
        if (cs_s[1]) rin.bits = '0;
        else if (bit_in) begin
            rin.bits = r.bits + 5'd1;
            rin.word = (r.bits == 5'd31);
        end
        if (r.word) begin
            unique case (r.state)
                HEADER: if (sh == 32'hFAB0_FAB1) rin.state = ADDR;
                ADDR: begin
                    rin.state = sh[20] ? DONE : DATA;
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

    always_ff @(posedge clk)
        if (!rst_n) r <= '0;
        else r <= rin;

    // No reset: only used once the control above says they are valid.
    always_ff @(posedge clk) begin
        sck_s <= {sck_s[1:0], sck};
        cs_s <= {cs_s[0], cs_n};
        mosi_s <= {mosi_s[0], mosi};
        if (bit_in) sh <= {sh[30:0], mosi_s[1]};
        if (r.word && r.state == ADDR) addr <= sh;
        for (int i = 0; i < ROWS; i++)
            if (r.word && r.state == DATA && r.row == RW'(i + 1)) data[i] <= sh;
    end

    assign done = (r.state == DONE);
    assign synced = (r.state != HEADER);
    assign dump = r.word && r.state == HEADER && sh == 32'hFAB0_FABD;
    assign tick = bit_in;
    assign idle = cs_s[1];
    assign settings = addr[8:0];
    for (genvar i = 0; i < ROWS; i++) begin : gen_row
        assign frame_data[i*32+:32] = data[i];
    end
    for (genvar c = 0; c < COLS; c++) begin : gen_col
        assign frame_strobe[c*20+:20] = {20{(|r.strobe) && addr[31:27] == 5'(c)}} & addr[19:0];
    end
    wire _unused = &{1'b0, addr[26:20]};
endmodule
`default_nettype wire
