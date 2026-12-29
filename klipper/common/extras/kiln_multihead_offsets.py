# [kiln_multihead_offsets]: each head's one offset (X, Y from T0, Z its
# nozzle's height) on a printer with several (docs/multihead.md), kept in
# [save_variables] as tool_offset_t<n>: [x, y, z]. kiln_multihead_align
# saves them, kiln_multihead_change applies them after a change. The
# Creator 5 keeps the same values with its nozzle floor
# (creator5_nozzle_floor) and doesn't use this section.
#
# And the floor. Z is known for what homed it, a probe or one head's nozzle;
# every other nozzle hangs higher or lower than that. A head's height is the
# Z where its nozzle meets the bed, so with that head in use and Z homed no
# move may end below it: refused with Klipper's "Move out of range" before
# anything moves. A head whose height isn't known may hang as low as
# max_height says: it isn't let down to the bed at all. With a bed mesh in
# use the floor follows the plate where that is lower. Homing and probing
# moves of the reference head go to the bed on purpose and are let through;
# so is measuring a nozzle, near the place it touches (measuring()).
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
import contextlib
import math

MESH_MAX = 0.5      # mm the floor follows a mesh down at most
EPS = 0.000001


class MultiheadOffsets:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.tools = config.getint('tools', 4, minval=1, maxval=16)
        self.min_drop = config.getfloat('min_height', -5.)
        self.max_drop = config.getfloat('max_height', 5.,
                                        above=self.min_drop)
        self.xy_offset_max = config.getfloat('max_xy', 2., above=0.)
        self.reference = config.getint('reference', 0, minval=-1,
                                       maxval=self.tools - 1)
        self.kin = self._orig_check_move = self.zone = None
        self.homing = False
        for event, cb in (
                ("klippy:connect", self._handle_connect),
                ("homing:homing_move_begin", lambda hmove: self._homing(1)),
                ("homing:homing_move_end", lambda hmove: self._homing(0))):
            self.printer.register_event_handler(event, cb)

    # The floor
    def _handle_connect(self):
        self.kin = self.printer.lookup_object('toolhead').get_kinematics()
        self._orig_check_move = self.kin.check_move
        self.kin.check_move = self._check_move

    def _homing(self, on):
        self.homing = bool(on)

    def floor_for(self, n):
        """The lowest Z head n may be at"""
        off = self.tool_offset(n)
        if off is not None:
            return off[2]
        return 0. if n == self.reference else self.max_drop

    def floor(self):
        """The lowest Z a move may end at now, None with no head in use.
        Nobody can say which one it is: the highest of all"""
        changer = self.printer.lookup_object('toolchanger', None)
        on = -1 if changer is None else changer.mounted()
        if on == -1:
            return None
        return self.floor_for(on) if on >= 0 else max(
            self.floor_for(n) for n in range(self.tools))

    @contextlib.contextmanager
    def measuring(self, cx, cy, radius):
        """Lets a head below its floor within radius of what it touches to
        be measured"""
        self.zone = (cx, cy, radius)
        try:
            yield
        finally:
            self.zone = None

    def _measured_here(self, move):
        if self.zone is None:
            return False
        cx, cy, radius = self.zone
        return all(math.hypot(p[0] - cx, p[1] - cy) <= radius
                   for p in (move.start_pos, move.end_pos))

    def _dip(self, pos):
        """How far the plate is below Z 0 here, by the mesh in use"""
        mesh = getattr(self.printer.lookup_object('bed_mesh', None),
                       'z_mesh', None)
        if mesh is None:
            return 0.
        return min(max(-mesh.calc_z(pos[0], pos[1]), 0.), MESH_MAX)

    def _z_homed(self):
        low, high = self.kin.limits[2]
        return low <= high

    def _check_move(self, move):
        z = move.end_pos[2]
        # (a move that goes up is the way out of being too low)
        if z < move.start_pos[2] - EPS or move.axes_d[0] or move.axes_d[1]:
            self._check_floor(move, z)
        self._orig_check_move(move)

    def _check_floor(self, move, z):
        floor = self.floor() if self._z_homed() else None
        if (floor is None or z >= floor - EPS
                or z >= floor - EPS - self._dip(move.end_pos)
                or self._measured_here(move)):
            return
        on = self.printer.lookup_object('toolchanger').mounted()
        if self.homing and on == self.reference:
            return
        raise move.move_error(
            "Move out of range: Z %.3f is below the floor %.3f, where T%s"
            " meets the bed%s" % (z, floor, on if on >= 0 else "?", ""
                                  if on < 0 or on == self.reference
                                  or self.tool_offset(on) is not None else
                                  " at the latest (its height isn't known:"
                                  " measure it)"))

    @staticmethod
    def offset_name(n):
        return 'tool_offset_t%d' % (n,)

    def drop_ok(self, z):
        return self.min_drop <= z <= self.max_drop

    def xy_offset_ok(self, x, y):
        return abs(x) <= self.xy_offset_max and abs(y) <= self.xy_offset_max

    def tool_offset(self, n):
        """(x, y, z), or None: never measured, or not usable"""
        sv = self.printer.lookup_object('save_variables', None)
        if sv is None:
            return None
        saved = (sv.get_status(None).get('variables') or {}).get(
            self.offset_name(n))
        try:
            x, y, z = (float(v) for v in saved)
        except (TypeError, ValueError):
            return None
        if (not all(math.isfinite(v) for v in (x, y, z))
                or not self.drop_ok(z) or not self.xy_offset_ok(x, y)):
            return None
        return x, y, z

    def set_tool_offset(self, n, x=None, y=None, z=None, what=None):
        """Save head n's offset with the parts given, the others as they
        are; it applies from the next change to that head"""
        what = what or "kiln_multihead_offsets"
        error = self.printer.command_error
        if self.printer.lookup_object('save_variables', None) is None:
            raise error("%s: needs [save_variables]" % (what,))
        old = self.tool_offset(n) or (0., 0., None)
        new = [o if v is None else v for o, v in zip(old, (x, y, z))]
        if new[2] is None:
            raise error("%s: T%d has no height yet" % (what, n))
        if not self.drop_ok(new[2]) or not self.xy_offset_ok(new[0], new[1]):
            raise error("%s: T%d X %+.3f Y %+.3f Z %.3f is out of range, not"
                        " saved" % ((what, n) + tuple(new)))
        self.printer.lookup_object('gcode').run_script_from_command(
            "SAVE_VARIABLE VARIABLE=%s VALUE=[%.4f,%.4f,%.4f]"
            % ((self.offset_name(n),) + tuple(new)))
        return old, new

    def get_status(self, eventtime):
        floor = self.floor()
        return {'offsets': [self.tool_offset(n) for n in range(self.tools)],
                'floors': [self.floor_for(n) for n in range(self.tools)],
                'floor': 0. if floor is None else floor,
                'floor_active': floor is not None}


def load_config(config):
    return MultiheadOffsets(config)
