`include "ma_assert.svh"
// FABulous BEL wrapper for pio_core (ADR 0031): flat ports only, protocol
// pins EXTERNAL (straight to pads, off the switch matrix), program/divisor/
// pin map from ConfigBits. Switch-matrix budget: 14 inputs (<= 32), 8 outputs
// (<= 8). ConfigBits layout (220 bits, LSB first): PROG[191:0] = 16 x 12-bit
// instructions (instruction n at [12n +: 12]), DIV[11:0], MAP[15:0]
// (pio_pkg::pio_map_t). Generate values with blocks/pio/sw/pio_asm.py.
(* FABulous, BelMap,
    PROG=0, PROG_1=1, PROG_2=2, PROG_3=3, PROG_4=4, PROG_5=5, PROG_6=6, PROG_7=7, PROG_8=8,
    PROG_9=9, PROG_10=10, PROG_11=11, PROG_12=12, PROG_13=13, PROG_14=14, PROG_15=15,
    PROG_16=16, PROG_17=17, PROG_18=18, PROG_19=19, PROG_20=20, PROG_21=21, PROG_22=22,
    PROG_23=23, PROG_24=24, PROG_25=25, PROG_26=26, PROG_27=27, PROG_28=28, PROG_29=29,
    PROG_30=30, PROG_31=31, PROG_32=32, PROG_33=33, PROG_34=34, PROG_35=35, PROG_36=36,
    PROG_37=37, PROG_38=38, PROG_39=39, PROG_40=40, PROG_41=41, PROG_42=42, PROG_43=43,
    PROG_44=44, PROG_45=45, PROG_46=46, PROG_47=47, PROG_48=48, PROG_49=49, PROG_50=50,
    PROG_51=51, PROG_52=52, PROG_53=53, PROG_54=54, PROG_55=55, PROG_56=56, PROG_57=57,
    PROG_58=58, PROG_59=59, PROG_60=60, PROG_61=61, PROG_62=62, PROG_63=63, PROG_64=64,
    PROG_65=65, PROG_66=66, PROG_67=67, PROG_68=68, PROG_69=69, PROG_70=70, PROG_71=71,
    PROG_72=72, PROG_73=73, PROG_74=74, PROG_75=75, PROG_76=76, PROG_77=77, PROG_78=78,
    PROG_79=79, PROG_80=80, PROG_81=81, PROG_82=82, PROG_83=83, PROG_84=84, PROG_85=85,
    PROG_86=86, PROG_87=87, PROG_88=88, PROG_89=89, PROG_90=90, PROG_91=91, PROG_92=92,
    PROG_93=93, PROG_94=94, PROG_95=95, PROG_96=96, PROG_97=97, PROG_98=98, PROG_99=99,
    PROG_100=100, PROG_101=101, PROG_102=102, PROG_103=103, PROG_104=104, PROG_105=105,
    PROG_106=106, PROG_107=107, PROG_108=108, PROG_109=109, PROG_110=110, PROG_111=111,
    PROG_112=112, PROG_113=113, PROG_114=114, PROG_115=115, PROG_116=116, PROG_117=117,
    PROG_118=118, PROG_119=119, PROG_120=120, PROG_121=121, PROG_122=122, PROG_123=123,
    PROG_124=124, PROG_125=125, PROG_126=126, PROG_127=127, PROG_128=128, PROG_129=129,
    PROG_130=130, PROG_131=131, PROG_132=132, PROG_133=133, PROG_134=134, PROG_135=135,
    PROG_136=136, PROG_137=137, PROG_138=138, PROG_139=139, PROG_140=140, PROG_141=141,
    PROG_142=142, PROG_143=143, PROG_144=144, PROG_145=145, PROG_146=146, PROG_147=147,
    PROG_148=148, PROG_149=149, PROG_150=150, PROG_151=151, PROG_152=152, PROG_153=153,
    PROG_154=154, PROG_155=155, PROG_156=156, PROG_157=157, PROG_158=158, PROG_159=159,
    PROG_160=160, PROG_161=161, PROG_162=162, PROG_163=163, PROG_164=164, PROG_165=165,
    PROG_166=166, PROG_167=167, PROG_168=168, PROG_169=169, PROG_170=170, PROG_171=171,
    PROG_172=172, PROG_173=173, PROG_174=174, PROG_175=175, PROG_176=176, PROG_177=177,
    PROG_178=178, PROG_179=179, PROG_180=180, PROG_181=181, PROG_182=182, PROG_183=183,
    PROG_184=184, PROG_185=185, PROG_186=186, PROG_187=187, PROG_188=188, PROG_189=189,
    PROG_190=190, PROG_191=191, DIV=192, DIV_1=193, DIV_2=194, DIV_3=195, DIV_4=196,
    DIV_5=197, DIV_6=198, DIV_7=199, DIV_8=200, DIV_9=201, DIV_10=202, DIV_11=203, MAP=204,
    MAP_1=205, MAP_2=206, MAP_3=207, MAP_4=208, MAP_5=209, MAP_6=210, MAP_7=211, MAP_8=212,
    MAP_9=213, MAP_10=214, MAP_11=215, MAP_12=216, MAP_13=217, MAP_14=218, MAP_15=219
*)
module pio_bel #(
    parameter int NoConfigBits = 220
) (
    (* FABulous, EXTERNAL, SHARED_PORT *) input logic UserCLK,
    input logic rst_n,
    input logic en,
    input logic [10:0] tx_tdata,
    input logic tx_tvalid,
    output logic tx_tready,
    output logic [3:0] rx_tdata,
    output logic rx_tvalid,
    output logic rx_tlast,
    input logic rx_tready,
    output logic irq,
    // Pin-track alignment only (tile CSV `NORTH,Co0,...,CARRY="dummy"`): keeps
    // UserCLK pins in line with LUT4AB's real carry chain. Leave unconnected
    // in user designs.
    (* CARRY="dummy" *) input logic dummy_carry_in,
    (* CARRY="dummy" *) output logic dummy_carry_out,
    (* FABulous, EXTERNAL *) input logic [3:0] pin_in,
    (* FABulous, EXTERNAL *) output logic [3:0] pin_out,
    (* FABulous, EXTERNAL *) output logic [3:0] pin_oe,
    (* FABulous, GLOBAL *) input logic [NoConfigBits-1:0] ConfigBits
);
  `MA_ASSERT_ELABOR(ConfigBitsMatchLayout, NoConfigBits == 220)

  assign dummy_carry_out = dummy_carry_in;

  pio_core #(
      .DEPTH(16),
      .TX_W (11),
      .ISR_W(9),
      .RX_W (4),
      .CNT_W(4),
      .DIV_W(12)
  ) BEL (
      .clk      (UserCLK),
      .rst_n    (rst_n),
      .en       (en),
      .cfg_prog (ConfigBits[191:0]),
      .cfg_div  (ConfigBits[203:192]),
      .cfg_map  (ConfigBits[219:204]),
      .pin_in   (pin_in),
      .pin_out  (pin_out),
      .pin_oe   (pin_oe),
      .tx_tdata (tx_tdata),
      .tx_tvalid(tx_tvalid),
      .tx_tready(tx_tready),
      .rx_tdata (rx_tdata),
      .rx_tvalid(rx_tvalid),
      .rx_tlast (rx_tlast),
      .rx_tready(rx_tready),
      .irq      (irq)
  );

endmodule : pio_bel
