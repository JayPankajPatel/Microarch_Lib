# Supply drop and current of the chip's power grid, with the fabric and the memories as loads.
# LibreLane's own report sees the fabric as a black box that draws nothing.
# usage: ODB=<final .odb> LIBS=<PDK libs.ref> FABRIC_W=0.0145 RAM_W=0.001 OUT=<prefix> openroad -exit ir_chip.tcl
read_db $::env(ODB)
read_liberty $::env(LIBS)/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib
read_liberty $::env(LIBS)/sg13cmos5l_sram/lib/RM_IHPSG13_1P_256x8_c3_bm_bist_typ_1p20V_25C.lib
create_clock -name clk -period 20 [get_ports clk]
set_propagated_clock clk
set_power_activity -global -activity 0.2 -duty 0.5
set_pdnsim_inst_power -inst fabric -power $::env(FABRIC_W)
foreach r {ram.lo ram.hi} { set_pdnsim_inst_power -inst $r -power $::env(RAM_W) }
foreach {net v} {VPWR 1.2 VGND 0} {
    set_pdnsim_net_voltage -net $net -voltage $v
    analyze_power_grid -net $net -enable_em -em_outfile $::env(OUT)_em_$net.csv
}
