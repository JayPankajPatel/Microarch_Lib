# Power grid of tt_um_jaypankajpatel_pio_fabric. Tiny Tapeout reserves TopMetal1 and only accepts
# Metal4 power straps at least 2.1 um wide that run the whole height of the slot. The
# fabric's own straps are 1 um, so they cannot be chip pins. Instead:
#   - wide Metal4 straps beside the fabric are the chip's power pins;
#   - Metal3 bars below and above the fabric join them;
#   - each fabric strap is extended in Metal4 over the bars and the cell rows above.
# pdngen stops a strap at the macro's edge, but the fabric's straps begin 1.26 um
# inside it (29 um in the first column), so the procedure at the end closes the gap.
source $::env(SCRIPTS_DIR)/openroad/common/set_global_connections.tcl
set_global_connections
set_voltage_domain -name CORE -power $::env(VDD_NET) -ground $::env(GND_NET)
define_pdn_grid -name top -starts_with POWER -voltage_domain CORE -pins Metal4

set ::pio_macro [[ord::get_db_block] findInst fabric]
set ::pio_box [$::pio_macro getBBox]
proc um {dbu} { expr {$dbu / double([[ord::get_db_tech] getDbUnitsPerMicron])} }
set mx0 [um [$::pio_box xMin]]; set mx1 [um [$::pio_box xMax]]
set my0 [um [$::pio_box yMin]]; set my1 [um [$::pio_box yMax]]
set core [ord::get_core_area]; set cx [lindex $core 0]; set cy [lindex $core 1]

# Rows under the bars could not reach their rails (the bars block the via stacks).
foreach row [[ord::get_db_block] getRows] {
    set b [$row getBBox]
    set lo [um [$b yMin]]; set hi [um [$b yMax]]
    if { $hi <= $my0 + 0.01 || ($lo < $my1 + 24 && $hi > $my1) } { odb::dbRow_destroy $row }
}

# Cut the rows above the fabric between the chip's wide straps and the fabric's first and last
# strap. Otherwise their thin Metal1 rails run parallel to the bars and carry up to 119% of the
# current that Metal1 may (signoff/em.py). Both parts have straps of their own.
proc cut_rows {from to} {
    set block [ord::get_db_block]; set u [[ord::get_db_tech] getDbUnitsPerMicron]
    foreach row [$block getRows] {
        set b [$row getBBox]
        if { [um [$b yMin]] < $::pio_top || [um [$b xMin]] >= $from || [um [$b xMax]] <= $to } { continue }
        set site [$row getSite]; set w [$site getWidth]; set y [$b yMin]; set x0 [$b xMin]
        set left [expr {int(($from * $u - $x0) / $w)}]
        set skip [expr {int(ceil(($to * $u - $x0) / $w))}]
        set name [$row getName]; set orient [$row getOrient]; set n [$row getSiteCount]
        odb::dbRow_destroy $row
        odb::dbRow_create $block ${name}_l $site $x0 $y $orient HORIZONTAL $left $w
        odb::dbRow_create $block ${name}_r $site [expr {$x0 + $skip * $w}] $y $orient HORIZONTAL [expr {$n - $skip}] $w
    }
}
set ::pio_top $my1
cut_rows 40 45
cut_rows [expr {$mx1 + 25}] [expr {$mx1 + 30}]

proc strap {layer net center width origin} {
    add_pdn_stripe -grid top -layer $layer -nets $net -width $width \
        -offset [expr {$center - $origin}] -pitch 2000 -number_of_straps 1
}
# Chip power pins, 5 um wide: one pair left of the fabric, three right.
foreach {v g} [list 8 16 [expr {$mx1 + 47}] [expr {$mx1 + 55}] [expr {$mx1 + 67}] \
                   [expr {$mx1 + 75}] [expr {$mx1 + 87}] [expr {$mx1 + 95}]] {
    strap Metal4 $::env(VDD_NET) $v 5 $cx
    strap Metal4 $::env(GND_NET) $g 5 $cx
}
# Bars, 6 um wide.
foreach {v g} [list [expr {$my0 - 14.5}] [expr {$my0 - 6}] [expr {$my1 + 6}] [expr {$my1 + 14.5}]] {
    strap Metal3 $::env(VDD_NET) $v 6 $cy
    strap Metal3 $::env(GND_NET) $g 6 $cy
}
# The fabric's straps, taken from its pins: x range, and how far up and down they reach
# (the corners above and below W_IO have no Metal4, so its straps start further in).
set ::pio_straps {}
foreach {net pin} [list $::env(VDD_NET) VPWR $::env(GND_NET) VGND] {
    set reach {}
    foreach mpin [[[$::pio_macro getMaster] findMTerm $pin] getMPins] {
        foreach b [$mpin getGeometry] {
            set x [list [$b xMin] [$b xMax]]; set lo [$b yMin]; set hi [$b yMax]
            if { [dict exists $reach $x] } {
                lassign [dict get $reach $x] l h
                set lo [expr {min($lo, $l)}]; set hi [expr {max($hi, $h)}]
            }
            dict set reach $x [list $lo $hi]
        }
    }
    dict for {x y} $reach {
        set x0 [expr {[lindex $x 0] + [$::pio_box xMin]}]; set x1 [expr {[lindex $x 1] + [$::pio_box xMin]}]
        # The fabric is mirrored top to bottom.
        set lo [expr {[$::pio_box yMax] - [lindex $y 1]}]; set hi [expr {[$::pio_box yMax] - [lindex $y 0]}]
        lappend ::pio_straps $net $x0 $x1 $lo $hi
        strap Metal4 $net [um [expr {($x0 + $x1) / 2}]] [um [expr {$x1 - $x0}]] $cx
    }
}
add_pdn_stripe -grid top -layer Metal1 -width $::env(PDN_RAIL_WIDTH) -followpins
add_pdn_connect -grid top -layers "Metal1 Metal4"
add_pdn_connect -grid top -layers "Metal3 Metal4"

rename pdngen pdngen_orig
proc pdngen {args} {
    pdngen_orig {*}$args
    set block [ord::get_db_block]
    set u [[ord::get_db_tech] getDbUnitsPerMicron]
    set m4 [[ord::get_db_tech] findLayer Metal4]
    set y0 [$::pio_box yMin]; set y1 [$::pio_box yMax]
    set bar [expr {6 * $u}]; set in [expr {2 * $u}]
    foreach {net x0 x1 lo hi} $::pio_straps {
        set wire [lindex [[$block findNet $net] getSWires] 0]
        odb::dbSBox_create $wire $m4 $x0 [expr {$y0 - $bar}] $x1 [expr {$lo + $in}] STRIPE
        odb::dbSBox_create $wire $m4 $x0 [expr {$hi - $in}] $x1 [expr {$y1 + $bar}] STRIPE
    }
    # SRAMs: carry their VDD and VSS straps down to the bars, and join VDD to VDDARRAY.
    set via {}
    foreach net [list $::env(VDD_NET) $::env(GND_NET)] {
        foreach b [[lindex [[$block findNet $net] getSWires] 0] getWires] {
            # on this supply's bar, not on a cell rail
            set bar_y [expr {$y1 + ($net eq $::env(VDD_NET) ? 6 : 14.5) * $u}]
            if { ![$b isVia] || abs(([$b yMin] + [$b yMax]) / 2 - $bar_y) > 0.5 * $u } { continue }
            set v [$b getBlockVia]
            if { $v ne "NULL" && [[$v getTopLayer] getName] eq "Metal4" && [[$v getBottomLayer] getName] eq "Metal3" && [$b xMax] - [$b xMin] < 2 * $u } {
                dict set via $net [list $v [expr {([$b yMin] + [$b yMax]) / 2}]]
            }
        }
    }
    puts "SRAM strap vias: $via"
    set skipped 0; set done 0
    foreach inst [$block getInsts] {
        if { ![string match RM_IHP* [[$inst getMaster] getName]] } { continue }
        set ox [[$inst getBBox] xMin]; set oy [[$inst getBBox] yMin]
        foreach {pin net} [list VDD! $::env(VDD_NET) VSS! $::env(GND_NET)] {
            set wire [lindex [[$block findNet $net] getSWires] 0]
            set joined 0
            lassign [dict get $via $net] v vy
            foreach mpin [[[$inst getMaster] findMTerm $pin] getMPins] { foreach g [$mpin getGeometry] {
                if { [[$g getTechLayer] getName] ne "Metal4" } { continue }
                set a [expr {$ox + [$g xMin]}]; set b [expr {$ox + [$g xMax]}]
                if { $pin eq "VDD!" && [$g yMax] < 40 * $u } {
                    odb::dbSBox_create $wire $m4 $a [expr {$oy + 29 * $u}] $b [expr {$oy + 39 * $u}] STRIPE
                }
                set clash 0
                foreach {n x0 x1 lo hi} $::pio_straps { if { $x0 < $b + 0.5 * $u && $x1 > $a - 0.5 * $u } { set clash 1 } }  ;# either supply: too close is a spacing error, overlapping doubles the vias
                if { $clash } { incr skipped; continue }
                odb::dbSBox_create $wire $m4 $a [expr {$vy - 3 * $u}] $b [expr {$oy + $in}] STRIPE
                odb::dbSBox_create $wire $v [expr {($a + $b) / 2}] $vy STRIPE
                incr done; incr joined
            } }
            puts "[$inst getName] $pin: $joined straps to the $net bar at y = [expr {$vy / double($u)}]"
        }
    }
    puts "SRAM straps joined to the bars: $done, left out next to a fabric strap: $skipped"
    # Only the wide straps are pins of the chip.
    foreach net [list $::env(VDD_NET) $::env(GND_NET)] {
        foreach bterm [[$block findNet $net] getBTerms] {
            foreach bpin [$bterm getBPins] {
                foreach b [$bpin getBoxes] {
                    if { [$b xMax] - [$b xMin] < 2.1 * $u } {
                        if { [llength [$bpin getBoxes]] == 1 } { odb::dbBPin_destroy $bpin; break }
                        odb::dbBox_destroy $b
                    }
                }
            }
        }
    }
}
