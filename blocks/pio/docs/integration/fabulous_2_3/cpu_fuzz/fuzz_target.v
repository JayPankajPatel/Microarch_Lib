`default_nettype none
// Two RISC-V cores behind one serial port. Outside of the chip: it only carries bits in and out and gives each
// core one instruction at a time.
//
// A frame is 64 clocks of sck, high bits first: an instruction, then the word that a load reads. In the second
// half of the next frame each core's result comes out: for a store its data xor its address, otherwise the
// address of the next instruction. 128 clocks without sck put both cores back to address 0; their registers stay.
module fuzz_target (
    input  wire clk, rst_n,
    input  wire sck, mosi,
    output wire miso_a, miso_b,
    // Core A's clock: whoever instantiates this passes on the next edge of clk while step_a is high.
    output wire step_a,
    input  wire clk_a
);
`ifdef FUZZ_BY_HAND
    // The testbench takes the port over to run a single test.
    reg by_hand = 0, hand_sck = 0, hand_data = 0;
    wire sck_in = by_hand ? hand_sck : sck, data_in = by_hand ? hand_data : mosi;
`else
    wire sck_in = sck, data_in = mosi;
`endif
    reg [1:0]  sck_r, mosi_r;
    reg [5:0]  n;      // of the next bit
    reg [7:0]  quiet;
    reg [63:0] in, held;  // a core works on one frame while the next comes in
    reg [31:0] out_a, out_b;
    reg        last, go;
    wire [31:0] res_a, res_b;
    wire rise = sck_r == 2'b01, fall = sck_r == 2'b10;
    wire idle = quiet[7];
    always @(posedge clk)
        if (!rst_n) begin
            sck_r <= 2'b11;  // the pin is pulled up until the chip drives it: that is no first bit
            mosi_r <= 2'd0; n <= 6'd0; quiet <= 8'h80; in <= 64'd0; held <= 64'd0; last <= 1'b0; go <= 1'b0;
            {out_a, out_b} <= 64'd0;
        end else begin
            sck_r <= {sck_r[0], sck_in};
            mosi_r <= {mosi_r[0], data_in};
            quiet <= rise || fall ? 8'd0 : quiet + {7'd0, !idle};
            last <= rise && n == 6'd63;
            go <= last;
            if (last) held <= in;
            if (rise) n <= idle ? 6'd1 : n + 6'd1;
            else if (idle) n <= 6'd0;
            if (rise) in <= {in[62:0], mosi_r[0]};
            // The first bit is there before clock 32 rises, the next ones after each fall.
            if (rise && n == 6'd30) {out_a, out_b} <= {res_a, res_b};
            else if (fall && n > 6'd32) {out_a, out_b} <= {out_a[30:0], 1'b0, out_b[30:0], 1'b0};
            else if (fall && n == 6'd0) {out_a, out_b} <= 64'd0;
        end
    assign miso_a = n[5] && out_a[31];
    assign miso_b = n[5] && out_b[31];
    wire rst = !rst_n || idle;
    `FUZZ_CORE_A a (.step(step_a), .clk_core(clk_a), .clk(clk), .rst(rst), .go(go), .instr(held[63:32]), .rdata(held[31:0]), .res(res_a));
    serv_step b (.step(), .clk_core(1'b0), .clk(clk), .rst(rst), .go(go), .instr(held[63:32]), .rdata(held[31:0]), .res(res_b));
endmodule

// A single-cycle core: its own clock gives one edge for each instruction.
module risc_step (output wire step, input wire clk_core, clk, rst, go, input wire [31:0] instr, rdata, output reg [31:0] res);
    reg [2:0] at;
    reg stored;
    assign step = at[0];
    wire [31:0] pc, adr, dat;
    wire we;
    always @(posedge clk)
        if (rst) begin
            at <= 3'd0; stored <= 1'b0; res <= 32'd0;
        end else begin
            at <= {at[1:0], go};
            if (at[0]) begin stored <= we; if (we) res <= dat ^ adr; end
            if (at[2] && !stored) res <= pc;
        end
    risc_netlist core (.clk(clk_core), .reset(rst), .Instr(instr), .ReadData(rdata), .PC(pc), .MemWrite(we),
                       .ALUResult(adr), .WriteData(dat));
endmodule

// SERV asks for an instruction, takes 40 to 70 clocks and asks for the next.
module serv_step (output wire step, input wire clk_core, clk, rst, go, input wire [31:0] instr, rdata, output reg [31:0] res);
    assign step = 1'b0;
    reg  give, run, stored, dack;
    wire icyc, dcyc, dwe;
    wire [31:0] iadr, dadr, ddat;
    always @(posedge clk)
        if (rst) begin
            {give, run, stored, dack} <= 4'd0; res <= 32'd0;
        end else begin
            dack <= dcyc && !dack;
            if (go) {give, run, stored} <= 3'b100;
            else if (give && icyc) {give, run} <= 2'b01;
            else if (run && icyc) begin run <= 1'b0; if (!stored) res <= iadr; end
            if (dcyc && dwe && !dack) begin res <= ddat ^ dadr; stored <= 1'b1; end
        end
    serv_rf_top #(.RESET_PC(32'd0)) core (
        .clk(clk), .i_rst(rst), .i_timer_irq(1'b0),
        .o_ibus_adr(iadr), .o_ibus_cyc(icyc), .i_ibus_rdt(instr), .i_ibus_ack(give && icyc),
        .o_dbus_adr(dadr), .o_dbus_dat(ddat), .o_dbus_sel(), .o_dbus_we(dwe), .o_dbus_cyc(dcyc),
        .i_dbus_rdt(rdata), .i_dbus_ack(dack),
        .o_ext_rs1(), .o_ext_rs2(), .o_ext_funct3(), .i_ext_rd(32'd0), .i_ext_ready(1'b0), .o_mdu_valid()
    );
endmodule
`default_nettype wire
