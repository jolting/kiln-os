# Tool docks' area, for the tool change only: on any printer whose head goes
# into docks (docs/multihead/README.md)
#
# Klipper's axis limits are one box that includes the docks, so without
# this any move inside the box is accepted: a slicer's, the console's, a
# screen jog's or a macro's can drive the head into a docked tool. Here
# every toolhead move is checked before it is queued: a move whose path
# enters the docks' area is refused with Klipper's "Move out of range"
# error, unless the tool change runs it (kiln_multihead_change's plan). The
# path counts, not only the end.
#
#   [kiln_dock_zone]
#   docks_at: y+
#       # the way into a dock from the bed: x+, x-, y+ or y-. That axis (the
#       # docks' axis) must home the other way, out of a dock
#   keep_out:
#     -50, 310, 450, 450
#       # the area: boxes, one per line, x_min, y_min, x_max, y_max
#       # (toolhead mm); a point inside any of them is in it. Edges are
#       # outside, so a lane or a purge spot on one stays reachable
#   #exit_speed: 20
#       # mm/s: the one move allowed from inside the area outside a tool
#       # change, straight out along the docks' axis, as the tool change
#       # leaves a dock, held to this speed (a head left in a dock after a
#       # failed change)
#   #changer: ...
#       # the tool changer's section, whose lane must be in front of the
#       # area (its module has a default)
#
# In the words of a printer whose docks are at the far end of X (x+), the
# Creator 5. Also refused, the axes' positions unknown to this check: a Y
# move with X unhomed (the head may be in a dock), and an X move past the
# area's front with Y unhomed. Homing: X homes along -X, straight out of a
# dock; its first move starts from a made-up X past the axis's end
# (Klipper's), the one move the area lets through for it. Y homes along the
# row of docks: G28 Y without X is refused before anything moves (motors
# stay on, the position kept) with X unhomed or the head past the front.
# A G28 that reaches homing some other way is refused when Y's homing
# starts, and Klipper turns the motors off then, as after any failed G28.
# The X homing move runs at the rail's homing_speed, not exit_speed: the
# head's place is unknown then. Moves without X or Y travel are not checked.
#
# With the docks along Y (y+, y-) X and Y change places. Klipper homes X
# before Y, which is the wrong order there, so G28 X Y is sent on as G28 Y,
# then G28 X. A plain G28 is Klipper's or the config's own (a
# homing_override that uses G28 X Y).
#
# With two carriages the area is the same for both.
#
# Not checked: FORCE_MOVE (it drives one stepper past the toolhead's
# checks) and SET_KINEMATIC_POSITION (it sets the position the area is
# checked against, without moving): both are for someone at the printer.
#
# Status: keep_out, tool_change (a tool change's moves are running), refused
# (count since start), last_refused.
#
# Our own code (moved from the Creator 5's module).
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging

EPS = 0.000001


def in_box(p, b):
    return (b[0] + EPS < p[0] < b[2] - EPS
            and b[1] + EPS < p[1] < b[3] - EPS)


def enters(p0, p1, box):
    """Where (0-1 along it) the straight path p0-p1 (x, y) first has a point
    strictly inside box (x_min, y_min, x_max, y_max), else None.
    Liang-Barsky on the box shrunk by EPS, so a path along an edge or ending
    on one stays outside."""
    x0, y0, x1, y1 = (box[0] + EPS, box[1] + EPS, box[2] - EPS,
                      box[3] - EPS)
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    t0, t1 = 0., 1.
    for p, q in ((-dx, p0[0] - x0), (dx, x1 - p0[0]),
                 (-dy, p0[1] - y0), (dy, y1 - p0[1])):
        if p == 0.:
            if q < 0.:
                return None
            continue
        t = q / p
        if p < 0.:
            if t > t1:
                return None
            t0 = max(t0, t)
        else:
            if t < t0:
                return None
            t1 = min(t1, t)
    return t0 if t0 <= t1 else None


class DockZone:
    NAME = "kiln_dock_zone"     # the config section
    DOCKS_AT = None             # the options' defaults; None: needed
    KEEP_OUT = None
    CHANGER = None

    def __init__(self, config):
        self.printer = config.get_printer()
        at = self._option(config, 'docks_at', self.DOCKS_AT).strip().lower()
        if at not in ('x+', 'x-', 'y+', 'y-'):
            raise config.error("%s: docks_at: x+, x-, y+ or y-"
                               % (self.NAME,))
        # The docks' axis (0: X), the way into one along it, the other axis
        # (the row of docks, or the bed's side)
        self.axis, self.sign = 'xy'.index(at[0]), 1. if at[1] == '+' else -1.
        self.row = 1 - self.axis
        self.a, self.r = "XY"[self.axis], "XY"[self.row]
        self.out = "%s%s" % ("-" if self.sign > 0. else "+", self.a)
        self.changer = config.get('changer', self.CHANGER)
        self.boxes = []
        for line in self._option(config, 'keep_out',
                                 self.KEEP_OUT).splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                box = tuple(float(v) for v in line.split(','))
            except ValueError:
                box = ()
            if len(box) != 4 or box[0] >= box[2] or box[1] >= box[3]:
                raise config.error(
                    "%s: keep_out '%s' is not x_min, y_min,"
                    " x_max, y_max with min < max (one box per line)"
                    % (self.NAME, line,))
            self.boxes.append(box)
        if not self.boxes:
            raise config.error("%s: keep_out has no box" % (self.NAME,))
        self.boxes = tuple(self.boxes)
        # The area's front edge along the docks' axis: the docks' lane,
        # homing the row's axis and the unhomed rule keep to it
        self.front = (min(b[self.axis] for b in self.boxes)
                      if self.sign > 0. else
                      max(b[self.axis + 2] for b in self.boxes))
        self.limit = self.sign * self.front + EPS
        self.exit_speed = config.getfloat('exit_speed', 20., above=0.,
                                          maxval=100.)
        self.depth = 0          # tool change moves running (nested)
        self.homing = False     # Klipper's home_rails running
        self.refused = 0
        self.last_refused = ''
        self.kin = None
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("homing:home_rails_begin",
                                            self._home_begin)
        self.printer.register_event_handler("homing:home_rails_end",
                                            self._home_end)
        # A failed G28 sends no home_rails_end; Klipper turns the motors
        # off then
        self.printer.register_event_handler("stepper_enable:motor_off",
                                            self._home_end)

    def _option(self, config, name, default):
        value = config.get(name, default)
        if value is None:
            raise config.error("%s: %s is needed" % (self.NAME, name))
        return value

    def _handle_connect(self):
        kin = self.printer.lookup_object('toolhead').get_kinematics()
        if not hasattr(kin, 'limits'):
            raise self.printer.config_error(
                "%s: kinematics without axis limits" % (self.NAME,))
        tc = (None if self.changer is None else
              self.printer.lookup_object(self.changer, None))
        lane = tc.dock_lane() if hasattr(tc, 'dock_lane') else None
        if lane is not None and self._past(lane):
            raise self.printer.config_error(
                "%s: [%s]'s lane, %s %.1f, is inside the docks' area (its"
                " front is %s %.1f): the docks' lane must be in front of it"
                % (self.NAME, self.changer, self.a, lane, self.a,
                   self.front))
        self.kin = kin
        # The docks' axis's travel end: a homing move's made-up start lies
        # past it
        rails = getattr(kin, 'rails', None)
        span = (rails[self.axis].get_range() if rails
                else kin.limits[self.axis])
        self.end = span[1] if self.sign > 0. else span[0]
        info = getattr(rails[self.axis], 'get_homing_info', None) \
            if rails else None
        if info is not None and info().positive_dir == (self.sign > 0.):
            raise self.printer.config_error(
                "%s: %s homes towards the docks" % (self.NAME, self.a))
        self._orig_check_move = kin.check_move
        kin.check_move = self._check_move
        # Outermost G28 (after safe_z_home's, Kiln's macros): homing along
        # the docks is checked before anything moves
        self.gcode = self.printer.lookup_object('gcode')
        self._prev_G28 = self.gcode.register_command('G28', None)
        if self._prev_G28 is not None:
            self.gcode.register_command('G28', self._cmd_G28)

    def _past(self, v):
        """Whether v on the docks' axis is past the area's front edge"""
        return self.sign * v > self.limit

    def _cmd_G28(self, gcmd):
        axes = [a for a in 'XYZ' if gcmd.get(a, None) is not None]
        if self.a in axes and self.r in axes and self.axis > self.row:
            # Klipper would home the row's axis first
            self._prev_G28(self._G28(self.a))
            axes.remove(self.a)
            gcmd = self._G28(*axes)
        elif self.r in axes and self.a not in axes:
            why = self._why_not_home_row()
            if why is not None:
                self._refuse_homing(why)
        self._prev_G28(gcmd)

    def _G28(self, *axes):
        return self.gcode.create_gcode_command(
            "G28", "G28 " + " ".join(axes), {a: '0' for a in axes})

    def _why_not_home_row(self):
        if not self._homed(self.axis):
            return ("G28 %s waits for %s to be homed (the head may be in a"
                    " tool dock): G28 %s first" % (self.r, self.a, self.a))
        v = self.printer.lookup_object('toolhead').get_position()[self.axis]
        if self._past(v):
            return ("G28 %s with the head at %s %.3f, past %s %g: %s homes"
                    " along the tool docks. Move to %s %g or %s first (from"
                    " a dock: straight along %s)" % (
                        self.r, self.a, v, self.a, self.front, self.r,
                        self.a, self.front,
                        "less" if self.sign > 0. else "more", self.out))
        return None

    def _home_begin(self, homing_state=None, rails=(), *args):
        # (a second carriage's rail has another name: any of the row's)
        axes = homing_state.get_axes() if hasattr(
            homing_state, 'get_axes') else ()
        names = [r.get_name() for r in rails]
        if self.kin is not None and (
                'stepper_' + self.r.lower() in names
                or list(axes) == [self.row]):
            why = self._why_not_home_row()
            if why is not None:
                self._refuse_homing(why)
        self.homing = True

    def _home_end(self, *args):
        self.homing = False

    def _refuse_homing(self, why):
        self.refused += 1
        self.last_refused = why
        logging.info("%s: refused homing: %s", self.NAME, why)
        raise self.printer.command_error("Homing refused: %s" % (why,))

    # The tool change's moves: the changer runs its plan inside
    def tool_change(self):
        zone = self

        class Allow:
            def __enter__(self):
                zone.depth += 1

            def __exit__(self, *exc):
                zone.depth = max(0, zone.depth - 1)
                return False
        return Allow()

    def inside(self, x, y):
        return any(in_box((x, y), b) for b in self.boxes)

    def describe(self):
        return "; ".join("X %g to %g, Y %g to %g" % (b[0], b[2], b[1], b[3])
                         for b in self.boxes)

    def covers(self, docks):
        """None when every dock, {head: (x, y)}, is inside the area, else
        why not"""
        for n, (x, y) in docks.items():
            if not self.inside(x, y):
                return ("T%d's dock (X %.1f, Y %.1f) is outside"
                        " [%s] keep_out (%s)"
                        % (n, x, y, self.NAME, self.describe()))
        return None

    def _homed(self, axis):
        low, high = self.kin.limits[axis]
        return low <= high

    def _refuse(self, move, why):
        self.refused += 1
        self.last_refused = why
        logging.info("%s: refused %s -> %s: %s", self.NAME,
                     tuple(round(v, 3) for v in move.start_pos[:2]),
                     tuple(round(v, 3) for v in move.end_pos[:2]), why)
        raise move.move_error("Move out of range: %s" % (why,))

    def _check(self, move):
        p0, p1 = move.start_pos, move.end_pos
        a, sign = self.axis, self.sign
        # Fast path, most print moves: both ends at or before the area's
        # front edge, X and Y homed. Every box starts at the front or past
        # it and edges are outside, so such a path cannot enter one
        if sign * p0[a] <= self.limit and sign * p1[a] <= self.limit:
            lim = self.kin.limits
            if lim[0][0] <= lim[0][1] and lim[1][0] <= lim[1][1]:
                return
        if self.depth:
            return
        # The move along the docks' axis (positive: into a dock) and across
        da, dr = sign * (p1[a] - p0[a]), p1[self.row] - p0[self.row]
        if abs(da) < EPS and abs(dr) < EPS:
            return                      # Z/E only
        if (self.homing and abs(dr) < EPS and da < 0.
                and sign * p0[a] > sign * self.end + EPS):
            return      # the docks' axis homing, from its made-up start
        if not self._homed(a):
            if abs(dr) >= EPS:
                self._refuse(move, "%s moves wait for %s to be homed (the"
                             " head may be in a tool dock)" % (self.r,
                                                               self.a))
            return                      # Klipper refuses the other itself
        if not self._homed(self.row):
            if abs(da) >= EPS and (self._past(p0[a]) or self._past(p1[a])):
                self._refuse(move, "%s %.3f with %s unhomed: past %s %g are"
                             " the tool docks" % (self.a, p1[a], self.r,
                                                  self.a, self.front))
            return
        if all(enters(p0, p1, b) is None for b in self.boxes):
            return
        if (self.inside(p0[0], p0[1]) and abs(dr) < EPS and da < 0.
                and all(enters(p0, p1, b) is None for b in self.boxes
                        if not in_box(p0, b))):
            # Straight out of a dock, slowly; through no box the head did
            # not start in
            move.limit_speed(self.exit_speed, move.accel)
            return
        self._refuse(move, "X %.3f Y %.3f to X %.3f Y %.3f enters the tool"
                     " docks' area (%s); only a tool change goes there"
                     % (p0[0], p0[1], p1[0], p1[1], self.describe()))

    def _check_move(self, move):
        self._check(move)
        self._orig_check_move(move)

    def get_status(self, eventtime=None):
        return {'keep_out': [list(b) for b in self.boxes],
                'tool_change': self.depth > 0,
                'refused': self.refused,
                'last_refused': self.last_refused}


def load_config(config):
    return DockZone(config)
