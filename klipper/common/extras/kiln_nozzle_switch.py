# [kiln_nozzle_switch]: how low each head's nozzle hangs, measured with one
# fixed switch that every nozzle presses in turn (tool.multi's nozzle_height
# = "nozzle_switch" in device.toml; docs/multihead/checklist.md).
#
#   SELECT_TOOL T=0, TOOL_ALIGN_HEIGHT TARGET=T0      the reference first
#   SELECT_TOOL T=<n>, TOOL_ALIGN_HEIGHT TARGET=T<n>  each other head
#   TOOL_ALIGN_SAVE AXES=Z                            saves the heights
#
# T0's nozzle is where Z homes (its height is 0, or the saved one), so where
# T0 presses the switch and where T<n> does differ by T<n>'s height. Home
# and level the gantry first; Z homed again, or the motors off, forgets T0's
# touch, because Z may have moved a little since.
#
# Nozzles must be clean, T0's above all: a strand under T0 makes every other
# head too low by as much, which prints into the bed. Under another head it
# makes that one too high.
#
# The switch may be in the area that [kiln_dock_zone] guards, beside the
# docks: the head goes there straight from in front of the area, at safe_z,
# and back the same way.
#
#   [kiln_nozzle_switch]
#   enable: False        # nothing moves until True
#   pin: ...             # the switch, closed while a nozzle presses it
#   x: ...               # where T0's nozzle is over it (toolhead mm)
#   y: ...
#   #tools: 4
#   #safe_z: 6           # clear of the switch with any nozzle (mm)
#   #z_search: 7         # how far below safe_z a touch may go (mm)
#   #max_difference: 1   # a head higher or lower than T0 by more is refused
#   #speed: 2            # touching speed (mm/s)
#   #travel_speed: 50
#   #retract: 1          # between two touches (mm)
#
# Never run on a printer; in kiln-sim on the Sovol M1D.
#
# Our own code; none of Sovol's or klipper-toolchanger's.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import contextlib

from . import kiln_multihead_align

NEAR = 2.       # mm around the switch where a nozzle may go below its floor


class NozzleSwitch(kiln_multihead_align.MultiheadAlign):
    NAME = "kiln_nozzle_switch"
    HEIGHTS = True
    FEATURE = "nozzle switch"
    DEFAULTS = {'safe_z': 6., 'z_search': 7., 'speed': 2.}

    def __init__(self, config):
        self.TOOLS = config.getint('tools', 4, minval=2, maxval=16)
        self.t0_touch = None    # the Z at which T0 pressed it
        kiln_multihead_align.MultiheadAlign.__init__(self, config)
        self.printer.register_event_handler("homing:home_rails_end",
                                            self._homed)
        self.printer.register_event_handler("stepper_enable:motor_off",
                                            self._forget)

    def setup(self, config):
        self.place = (config.getfloat('x'), config.getfloat('y'))
        self.max_difference = config.getfloat('max_difference', 1., above=0.)
        self.endstop = None
        if self.enable:
            self.endstop = self.printer.lookup_object('pins').setup_pin(
                'endstop', config.get('pin'))

    def _homed(self, homing_state=None, *args):
        if homing_state is None or 2 in homing_state.get_axes():
            self._forget()

    def _forget(self, *args):
        self.t0_touch = None
        self.heights = {}

    def clear(self):
        kiln_multihead_align.MultiheadAlign.clear(self)
        self._forget()

    def contact(self):
        return self.endstop

    def measure(self, gcmd, target):
        raise gcmd.error("TOOL_ALIGN_MEASURE: a switch says nothing about X"
                         " and Y: TOOL_ALIGN_HEIGHT measures the heights")

    # Where, and how it gets there
    def height_place(self, target):
        if target != "T0" and self.t0_touch is None:
            raise self.gcode.error(
                "TOOL_ALIGN_HEIGHT %s: T0 first (SELECT_TOOL T=0,"
                " TOOL_ALIGN_HEIGHT TARGET=T0): the others are measured"
                " against it, since Z was homed" % (target,))
        if self.store() is None:
            raise self.gcode.error("TOOL_ALIGN_HEIGHT: needs [%s]"
                                   % (self.STORE,))
        x, y, _z = self.store().tool_offset(int(target[1:])) or (0., 0., 0.)
        return self.place[0] + x, self.place[1] + y, self.t0_touch

    @contextlib.contextmanager
    def height_zone(self, cx, cy):
        # (the guard stays open: after a touch the head is a few thousandths
        # off in X and Y, and the next one starts with that)
        guard = self._guard(cx, cy)
        with self.zone(cx, cy, NEAR):
            with (contextlib.nullcontext() if guard is None
                  else guard.tool_change()):
                yield

    def _guard(self, cx, cy):
        guard = self.printer.lookup_object('kiln_dock_zone', None)
        return guard if guard is not None and guard.inside(cx, cy) else None

    def go_over(self, toolhead, cx, cy):
        guard = self._guard(cx, cy)
        if guard is None:
            kiln_multihead_align.MultiheadAlign.go_over(self, toolhead, cx,
                                                        cy)
            return
        pos = toolhead.get_position()
        if guard.inside(pos[0], pos[1]):
            raise self.gcode.error("TOOL_ALIGN_HEIGHT: the head is in the"
                                   " docks' area: move it out first")
        if pos[2] < self.safe_z:
            self._move(toolhead, [None, None, self.safe_z], self.travel_speed)
        # In front of it, along the front, then straight in
        self._move(toolhead, self._front(guard, cx, cy), self.travel_speed)
        with guard.tool_change():
            self._move(toolhead, [cx, cy, None], self.travel_speed)
        self._move(toolhead, [None, None, self.safe_z], self.travel_speed)

    def go_away(self, toolhead):
        cx, cy = toolhead.get_position()[:2]
        guard = self._guard(cx, cy)
        if guard is not None:
            with guard.tool_change():
                self._move(toolhead, self._front(guard, cx, cy),
                           self.travel_speed)

    @staticmethod
    def _front(guard, cx, cy):
        front = [cx, cy, None]
        front[guard.axis] = guard.front
        return front

    # What the touches say
    def height_from(self, target, z, zero):
        t0 = self.store().tool_offset(0)
        t0 = t0[2] if t0 is not None else 0.
        if target == "T0":
            self.t0_touch = z
            return t0
        if abs(z - zero) > self.max_difference:
            raise self.gcode.error(
                "TOOL_ALIGN_HEIGHT %s: %.3f mm from T0, more than %.1f: is"
                " the nozzle in all the way, are both tips clean?"
                % (target, z - zero, self.max_difference))
        return z - zero + t0


def load_config(config):
    return NozzleSwitch(config)
