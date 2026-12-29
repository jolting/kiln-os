# A STARTING POINT for the Sovol M1D's nozzle change on Kiln's shared code
# (../README.md). Run on stock Klipper in kiln-sim only, NEVER ON AN M1D.
#
# Two carriages on one gantry: T0 is fixed on the left one, with a lift of
# its own. The right one, the changer, takes one of six nozzles from the
# docks behind the bed. In a dock a key holds the changer's lock, so its
# extruder motor turns it: forward locks the nozzle on, back lets it go.
#
#   [m1d_toolchange]
#   enable: False
#   dry_run: True
#   dock_x: 55.5, 97.5, 139.5, 181.5, 223.5, 265.5     # T1 to T6
#   dock_y: 357.25
#   #lane_y: 300         # clear of the docks: carriages switch and travel here
#   #front_y: 330        # in front of the docks: slow from here on
#   #park_x: -12, 370    # each carriage's place while the other one works
#   #turn: 3.5           # mm of extruder that turn the lock
#   #turn_speed: 10
#   #lift_down: -2.6     # T0's lift at work; 0 is up
#   lock_buttons: -, lock             # its one switch
#   extruder_motor: -, changer        # [extruder_stepper changer]
#
# The numbers are DIEHARDave's config for the simulator (kiln-sim
# py/m1d/config/changer.cfg), which has them from Sovol's.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from . import kiln_multihead_change
from .kiln_multihead_change import CARRIAGE, DOCKED, IN_DOCK


class M1dToolchange(kiln_multihead_change.MultiheadChange):
    NAME = "m1d_toolchange"
    TOOLS = 7
    CARRIAGES = ((0,), (1, 2, 3, 4, 5, 6))
    FIXED = (0,)
    DOCK_ZONE = "kiln_dock_zone"

    def __init__(self, config):
        kiln_multihead_change.MultiheadChange.__init__(self, config)
        self.dock_x = self._floats(config, 'dock_x', 6)
        self.dock_y = config.getfloat('dock_y', None)
        self.lane_y = config.getfloat('lane_y', 300., above=0.)
        self.front_y = config.getfloat('front_y', 330., above=self.lane_y)
        self.park_x = self._floats(config, 'park_x', 2) or [-12., 370.]
        self.turn = config.getfloat('turn', 3.5, above=0., maxval=10.)
        self.turn_speed = config.getfloat('turn_speed', 10., above=0.)
        self.lift_down = config.getfloat('lift_down', -2.6, maxval=0.)

    # Where things are
    def docks(self):
        if self.dock_x is None or self.dock_y is None:
            return None
        return self.dock_x, self.dock_y

    def check_docks(self):
        if self.docks() is None:
            return "dock_x and dock_y are not both set"
        if self.front_y > self.dock_y - 5.:
            return "front_y is not in front of the docks"
        return self.dock_zone().covers(
            {n: (x, self.dock_y) for n, x in enumerate(self.dock_x, 1)})

    def dock_lane(self):
        return self.lane_y

    def in_lane(self, pos):
        return pos[1] <= self.lane_y

    def lane_return(self, pos):
        # Where both carriages can go
        return min(max(pos[0], 60.), 300.), min(pos[1], self.lane_y)

    def active_carriage(self):
        dc = self.printer.lookup_object('dual_carriage').get_status(
            self.reactor.monotonic())
        return 0 if dc.get('carriage_0') == 'PRIMARY' else 1

    # The moves
    def _lane(self, there):
        return [] if there else [('move', None, self.lane_y, None,
                                  self.dock_speed)]

    def switch_steps(self, docks, old, new, lane=False):
        lift = 0. if new else self.lift_down
        return (self._lane(lane)
                + [('move', None, self.lane_y, None, self._travel()),
                   ('move', self.park_x[old], None, None, self._travel()),
                   ('gcode', "SET_DUAL_CARRIAGE CARRIAGE=%d" % (new,)),
                   ('gcode', "MANUAL_STEPPER STEPPER=extruder_z_stepper"
                    " MOVE=%.2f SPEED=5" % (lift,))])

    def _turn(self, mm):
        return ('gcode', "FORCE_MOVE STEPPER=\"extruder_stepper %s\""
                " DISTANCE=%.3f VELOCITY=%.3f ACCEL=100"
                % (self.extruder_motors[1], mm, self.turn_speed))

    def _dock(self, n, lane):
        return (self._lane(lane)
                + [('move', self.dock_x[n - 1], None, None, self._travel()),
                   ('move', None, self.front_y, None, self._travel()),
                   ('move', None, self.dock_y, None, self.dock_speed)])

    def _out(self):
        return ('move', None, self.lane_y, None, self.dock_speed)

    def drop_steps(self, docks, n, lane=False):
        return ([('phase', 'dropping', n)] + self.sensor_off(n)
                + self._dock(n, lane)
                + [('check', n, IN_DOCK), self._turn(-self.turn),
                   self._out(), ('check', n, DOCKED)])

    def pick_steps(self, docks, n, released=False, lane=False):
        return ([('phase', 'picking', n)] + self._dock(n, lane)
                + [self._turn(self.turn), ('check', n, IN_DOCK),
                   self._out(), ('check', n, CARRIAGE)]
                + self.activate_steps(n) + self.sensor_on(n))

    def way_out(self):
        pos = self.printer.lookup_object('toolhead').get_position()
        if not self.dock_zone().inside(pos[0], pos[1]):
            return []
        n = next((i for i, x in enumerate(self.dock_x, 1)
                  if abs(x - pos[0]) < .5), None)
        others = [i for i in self.carriages[1]
                  if i != n and self.tool_state(i) != DOCKED]
        if self.active() != 1 or n is None or others:
            raise self.gcode.error("the changer is at the docks and the"
                                   " switches don't say that it can leave"
                                   " (%s)" % (self.explain(),))
        # The nozzle isn't in its dock: out with it. In it: let go first
        if self.tool_state(n) != DOCKED:
            return [self._out()]
        return [self._turn(-self.turn), self._out(), ('check', n, DOCKED)]


def load_config(config):
    return M1dToolchange(config)
