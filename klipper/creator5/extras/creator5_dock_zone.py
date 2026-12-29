# Creator 5: the tool docks' area, for the tool change only
#
# The four tool docks sit side by side along Y at the far end of X (about
# X 297, Y 56-205). Klipper's axis limits are one box that includes them,
# so without this any move inside the box is accepted: a slicer's, the
# console's, a screen jog's or a macro's can drive the head into a docked
# tool. The shared guard (kiln_dock_zone.py: what it refuses, how homing
# goes, what it doesn't check) with this printer's docks: a move whose path
# enters their area is refused, unless the tool change runs it
# (creator5_toolchange's plan, which TOOL_RECOVER's park also runs). X 250
# Y 10 to X 262 Y 250 cuts across the docked tools and is refused too.
#
#   [creator5_dock_zone]
#   #keep_out:
#   #  256, -10, 400, 255
#   #  276, 240, 400, 270
#       # the area: boxes, one per line, x_min, y_min, x_max, y_max
#       # (toolhead mm); a point inside any of them is in it. Edges are
#       # outside, so the purge spot (X 274, Y 255) and the docks' lane at
#       # X 250 stay reachable. Past X 256 a moving head clips a docked
#       # nozzle (OpenCreator's note); at X 274 Y 250 the held tool is 1
#       # mm or less from the docked T3's +Y latch handle (checked on the
#       # printer 2026-12-22), so the box ends 5 mm past that. The docks are
#       # identical, so the docked T0 reaches at most as far toward the
#       # front (to about Y 12), with the dock wall's front step beyond
#       # it: the first box runs past Y's position_min (-5); nothing of
#       # Kiln's goes there. The second is the corner behind the purge
#       # spot: the wall steps forward past T3, and a held tool reaches it
#       # past about X 276 (stock purged at X 273-275); it starts below Y
#       # 255 so the two overlap and no edge runs between them. The same
#       # boxes as [kiln_nozzle_wipe] keep_out (print.cfg).
#   #exit_speed: 20
#       # mm/s: the one move allowed from inside the area outside a tool
#       # change, straight out along -X (Y unchanged), as the tool change
#       # leaves a dock, held to this speed (a head left in a dock after a
#       # failed change)
#
# Homing: X homes along -X toward X 0, straight out of a dock, as the tool
# change leaves one, at the rail's homing_speed (40 mm/s), not exit_speed:
# the head's place is unknown then, and a head left in a dock is empty (the
# tool change puts a tool back before it gives up). Y homes along -Y, down
# the row of docks. Z: creator5_nozzle_floor's.
#
# A tool change refuses to start without this section, or when a dock
# lies outside the area (creator5_toolchange's gate, covers()).
#
# Status (printer.creator5_dock_zone): keep_out, tool_change (a tool
# change's moves are running), refused (count since start), last_refused.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from . import kiln_dock_zone


class Creator5DockZone(kiln_dock_zone.DockZone):
    NAME = "creator5_dock_zone"
    DOCKS_AT = "x+"
    KEEP_OUT = "256, -10, 400, 255\n276, 240, 400, 270"
    CHANGER = "creator5_toolchange"


def load_config(config):
    return Creator5DockZone(config)
