# Configuration loading on the stitched fabric: FrameData launched at 0, latch
# strobe open T..3T, next write 5T (ConfigFSM long_frame_strobe; one write per 5 clocks).
set P $::env(P); set LIB $::env(LIB); set T $::env(TCLK)
read_liberty $LIB/sg13cmos5l_stdcell_$::env(CORNER).lib
foreach t {W_IO LUT4AB PIO_SEQ3E N_term_single S_term_single N_term_PIO_SEQ2 S_term_PIO_SEQ2} { read_verilog $P/Tile/$t/macro/final_views/nl/$t.nl.v }
read_verilog $P/Fabric/macro/final_views/nl/eFPGA.nl.v
link_design eFPGA
foreach i [get_cells Tile_*] {
  set n [get_full_name $i]; set t [get_property $i ref_name]
  read_spef -path $n $P/Tile/$t/macro/final_views/spef/nom/$t.nom.spef
}
create_clock -name cfg -period [expr 5*$T] -waveform [list 0 [expr $T/2.0]]
create_clock -name strobe -period [expr 5*$T] -waveform [list $T [expr 3*$T]] [get_ports FrameStrobe*]
set_propagated_clock [get_clocks strobe]
set_input_delay 0 -clock cfg [get_ports FrameData*]
set_input_transition 0.3 [get_ports {FrameData* FrameStrobe*}]
set lat [all_registers -level_sensitive -data_pins]
puts "LATCHES [llength $lat]"
puts "== DATA_MAX";  report_checks -path_delay max -from [get_ports FrameData*] -to $lat -format full_clock_expanded -digits 3
puts "== DATA_MIN";  report_checks -path_delay min -from [get_ports FrameData*] -to $lat -format full_clock_expanded -digits 3
puts "== SLEW"; report_check_types -max_slew -max_cap -violators
exit
