# [kiln_multihead_offsets]: each head's one offset (X, Y from T0, Z its
# nozzle's height) on a printer with several (docs/multihead/README.md), and
# the floor that keeps its nozzle off the bed: kiln_nozzle_floor.py, with
# KILN_Z_OFFSET, KILN_XY_OFFSET and NOZZLE_FLOOR. kiln_multihead_align saves
# the offsets, kiln_multihead_change applies them after a change. The
# Creator 5 has a section of its own for the same (creator5_nozzle_floor).
#
# Homing and probing moves of the reference head go to the bed on purpose
# and are let through; so is a move straight up, the way out of being too
# low. A head whose height isn't known may hang as low as max_height says.
#
#   [kiln_multihead_offsets]
#   #tools: 4
#   #reference: 0        # the head Z homes with, its height 0 unless saved;
#                        # -1: Z homes with something else, every head's
#                        # height must be measured
#   #min_height: -5      # a height outside these is refused (mm)
#   #max_height: 5
#   #max_xy: 2           # an X or Y offset beyond +-this is refused (mm)
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from . import kiln_nozzle_floor

EPS = 0.000001


class MultiheadOffsets(kiln_nozzle_floor.NozzleFloor):
    NAME = "kiln_multihead_offsets"

    def __init__(self, config):
        tools = config.getint('tools', 4, minval=1, maxval=16)
        self.min_drop = config.getfloat('min_height', -5.)
        self.max_drop = config.getfloat('max_height', 5.,
                                        above=self.min_drop)
        self.xy_offset_max = config.getfloat('max_xy', 2., above=0.)
        self.reference = config.getint('reference', 0, minval=-1,
                                       maxval=tools - 1)
        self.homing = False
        kiln_nozzle_floor.NozzleFloor.__init__(self, config, tools)
        for event, on in (("homing:homing_move_begin", True),
                          ("homing:homing_move_end", False)):
            self.printer.register_event_handler(
                event, lambda hmove, on=on: setattr(self, 'homing', on))

    def tools_on(self):
        changer = self.printer.lookup_object('toolchanger', None)
        on = -1 if changer is None else changer.mounted()
        if on == -1:
            return []
        return [on] if on >= 0 else list(range(self.tools))

    def unknown_drop(self, n):
        return 0. if n == self.reference else self.max_drop

    def exempt(self, move):
        if (move.end_pos[2] > move.start_pos[2] + EPS
                and not move.axes_d[0] and not move.axes_d[1]):
            return True
        return self.homing and self.tools_on() == [self.reference]

    def floor_says(self):
        on = self.tools_on()
        if len(on) != 1:
            return " (the switches don't say which head is on)"
        n = on[0]
        if self.offsets[n][2] is None and n != self.reference:
            return (", where T%d meets the bed at the latest (its height"
                    " isn't known: measure it)" % (n,))
        return ", where T%d meets the bed" % (n,)


def load_config(config):
    return MultiheadOffsets(config)
