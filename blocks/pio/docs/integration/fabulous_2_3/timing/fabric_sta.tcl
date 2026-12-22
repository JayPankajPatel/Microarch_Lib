# Speed of one configured design on the stitched fabric.
#   MODE=edges : list the arcs the bitstream makes inactive (input to cut_loops.py)
#   MODE=time  : time the loop-free netlist in CUT; must report no loops
# Env: LIB (Liberty dir), CORNER, CASE (bitstream_case.py output),
#      DIRS ("<module> <final_views dir>" pairs, including eFPGA)
read_liberty $::env(LIB)/sg13cmos5l_stdcell_$::env(CORNER).lib
array set dir $::env(DIRS)
if {$::env(MODE) eq "edges"} {
  foreach t [array names dir] { read_verilog $dir($t)/nl/$t.nl.v }
} else {
  foreach f [glob $::env(CUT)/*.v] { read_verilog $f }
}
link_design eFPGA
source $::env(CASE)
create_clock -name UserCLK -period 40 [get_ports UserCLK]
set_propagated_clock UserCLK
if {$::env(MODE) eq "edges"} { report_disabled_edges; exit }

foreach i [get_cells Tile_*] {
  regsub {__.*} [get_property $i ref_name] {} t
  read_spef -path [get_full_name $i] $dir($t)/spef/nom/$t.nom.spef
}
puts "LOOPS"; check_setup -loops
set from {}; set to {}
foreach c $used_regs { set n [get_full_name $c]; lappend from $n/CLK; lappend to $n/D }
foreach d {max min} {
  puts "PATH $d"
  report_checks -path_delay $d -from [get_pins $from] -to [get_pins $to] -format full_clock_expanded -digits 3
}
exit
