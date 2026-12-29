# Keeping every nozzle off the bed, on a printer with several heads
# (docs/multihead/README.md, checklist.md).
#
# Z is known for what homed it: a probe's pin, a coil, one head's nozzle.
# Every other nozzle hangs higher or lower than that. A head's height is the
# Z where its nozzle meets the bed; with that head in use and Z homed no move
# may end below it. A move that would is refused with Klipper's "Move out of
# range" error, before anything moves. For a head with no height known the
# floor is where it could be at worst (unknown_drop).
#
# One offset per head: [x, y, z] in [save_variables] as tool_offset_t<n>.
# x, y: its nozzle from T0's, z: its height. Whatever measured it last set
# it, whole, with nothing kept on top (set_tool_offset). The tool change
# applies it after a pick-up.
#
#   KILN_Z_OFFSET                      each tool's height and its source
#   KILN_Z_OFFSET [T=n] SET=<mm>       tool n's height (default: the tool on
#   KILN_Z_OFFSET [T=n] ADJUST=<mm>    the carriage): + raises the nozzle off
#                                      the bed; on the carriage the live
#                                      G-code offset follows (MOVE=0)
#   KILN_Z_OFFSET SAVE=1               the tool on the carriage's live Z
#                                      offset (its height plus a babystep,
#                                      the screen's Z adjust) saved as its
#                                      height
#   KILN_Z_OFFSET ALL=1 ADJUST=<mm>    the bed's height, for every nozzle:
#                                      all known heights by the same step
#                                      (at most 0.5), all or none; what
#                                      one nozzle has over another stays
#   KILN_XY_OFFSET                     each tool's X/Y offset
#   KILN_XY_OFFSET [T=n] [X=|Y=]       set or adjust tool n's (+ moves its
#   KILN_XY_OFFSET [T=n] [ADJUST_X=|ADJUST_Y=]   printed lines toward +X/+Y)
#   NOZZLE_FLOOR                       the heights and the floor now
#
# With a bed mesh in use the floor follows the plate where the mesh found it
# lower (_dip): the mesh takes a first layer down there, and it is the same
# distance over the plate. Never higher: a G-code Z at or over 0 already
# clears a high spot.
#
# Measuring a nozzle needs it below the floor, at one place: zone_at() opens it
# there and nowhere else.
#
# Klipper has no hook for an extra move check; this wraps the kinematics'
# check_move (one more comparison per move).
#
# A printer's section subclasses NozzleFloor and says which heads are on
# (tools_on); the Creator 5's is creator5_nozzle_floor, any other's
# kiln_multihead_offsets.
#
# Our own code (moved from the Creator 5's module).
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import contextlib, logging, math

# How much one KILN_Z_OFFSET ALL=1 may move every height (mm), and how far
# below a tool's height a dip in the bed mesh may let it down
ALL_MAX = 0.5
MESH_MAX = 0.5


class NozzleFloor:
    NAME = "nozzle_floor"       # the config section, for messages
    MEASURE = "measure it"      # what gives a head its first height
    FEATURE = "what measures it"        # what zone_at() is open for

    def __init__(self, config, tools):
        """The printer's class sets min_drop, max_drop and xy_offset_max"""
        self.printer = config.get_printer()
        self.tools = tools
        self.offsets = [[0., 0., None] for n in range(tools)]
        self.override = None    # heights from the config: replace the saved
        self.zone = None
        self.kin = None
        self._orig_check_move = None
        gcode = self.printer.lookup_object('gcode')
        for cmd in ("NOZZLE_FLOOR", "KILN_Z_OFFSET", "KILN_XY_OFFSET"):
            gcode.register_command(cmd, getattr(self, "cmd_" + cmd),
                                   desc=getattr(self, "cmd_%s_help" % (cmd,)))
        self.drops = [self.unknown_drop(n) for n in range(tools)]
        self.sources = ['default'] * tools
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)

    # What a printer says
    def tools_on(self):
        """The heads that may be at work now (none: no floor). More than one
        when nobody can say which: the highest floor of them counts"""
        raise NotImplementedError

    def unknown_drop(self, n):
        """The floor for head n while its height isn't known"""
        return self.max_drop

    def older_offsets(self, saved):
        """Per head ([x, y, z or None], source) for one with nothing saved"""
        return [([0., 0., None], 'default') for n in range(self.tools)]

    def exempt(self, move):
        """A move the floor lets through whatever its Z"""
        return False

    def floor_says(self):
        """What the refusal adds to the two numbers"""
        return ""

    def change(self):
        """The tool change module (kiln_multihead_change), or None"""
        return getattr(self.printer.lookup_object('toolchanger', None),
                       'owner', None)

    def _handle_connect(self):
        kin = self.printer.lookup_object('toolhead').get_kinematics()
        if not hasattr(kin, 'limits'):
            raise self.printer.config_error(
                "%s: kinematics without axis limits" % (self.NAME,))
        self.kin = kin
        self._orig_check_move = kin.check_move
        kin.check_move = self._check_move

    def _handle_ready(self):
        self.load_offsets()

    # Each head's offset: one saved value per head
    def _saved(self):
        """[save_variables]' variables, or {}"""
        sv = self.printer.lookup_object('save_variables', None)
        if sv is None:
            return {}
        return sv.get_status(None).get('variables', {}) or {}

    @staticmethod
    def _numbers(value, count):
        """A list of `count` numbers (or more), or None"""
        try:
            v = [float(x) for x in value]
        except (TypeError, ValueError):
            return None
        if len(v) < count or any(math.isnan(x) for x in v[:count]):
            return None
        return v

    @staticmethod
    def offset_name(number):
        return 'tool_offset_t%d' % (number,)

    def drop_ok(self, z):
        return self.min_drop - 1e-9 <= z <= self.max_drop + 1e-9

    def xy_offset_ok(self, x, y):
        lim = self.xy_offset_max + 1e-9
        return abs(x) <= lim and abs(y) <= lim

    def load_offsets(self):
        """Each tool's [x, y, z] (z None: no height known) and its source:
        'saved' (tool_offset_t<n>), one of older_offsets, 'config' (a
        height from the config), or 'default'"""
        saved = self._saved()
        older = None
        offsets, sources = [], []
        for n in range(self.tools):
            v = self._numbers(saved.get(self.offset_name(n)), 3)
            if v is not None and not (self.drop_ok(v[2])
                                      and self.xy_offset_ok(v[0], v[1])):
                logging.info("%s: T%d saved offset %r"
                             " out of range, not used", self.NAME, n,
                             saved.get(self.offset_name(n)))
                v = None
            if v is not None:
                off, source = list(v[:3]), 'saved'
            else:
                if older is None:
                    older = self.older_offsets(saved)
                off, source = older[n]
                if off[2] is not None and not self.xy_offset_ok(off[0],
                                                                off[1]):
                    off[0], off[1] = 0., 0.
            if self.override is not None:
                off[2], source = self.override[n], 'config'
            offsets.append(off)
            sources.append(source)
        self.offsets, self.sources = offsets, sources
        self.drops = [o[2] if o[2] is not None else self.unknown_drop(n)
                      for n, o in enumerate(offsets)]

    def tool_offset(self, number):
        """(x, y, z) G-code offset for tool `number`, or None without a
        known height (unknown_drop is a floor only, never a nozzle
        height)"""
        self.load_offsets()
        off = self.offsets[number]
        if off[2] is None:
            return None
        return tuple(off)

    def set_tool_offset(self, number, x=None, y=None, z=None, what=None,
                        live=True):
        """Save tool `number`'s offset with the parts given (the others as
        they are), the one value every calibration writes; the live G-code
        offset follows when that tool is on the carriage (live=False: it
        holds the new value already). Returns the old and new [x, y, z]."""
        what = what or self.NAME
        if self.printer.lookup_object('save_variables', None) is None:
            raise self.printer.command_error("%s: needs [save_variables]"
                                             % (what,))
        self.load_offsets()
        old = list(self.offsets[number])
        new = [old[0] if x is None else x, old[1] if y is None else y,
               old[2] if z is None else z]
        if new[2] is None:
            raise self.printer.command_error(
                "%s: T%d has no nozzle height yet (%s first)"
                % (what, number, self.MEASURE))
        if not self.drop_ok(new[2]):
            raise self.printer.command_error(
                "%s: T%d height Z %.3f outside %.1f..%.1f mm, not saved"
                % (what, number, new[2], self.min_drop, self.max_drop))
        if not self.xy_offset_ok(new[0], new[1]):
            raise self.printer.command_error(
                "%s: T%d X %+.3f Y %+.3f outside +-%.1f mm, not saved"
                % (what, number, new[0], new[1], self.xy_offset_max))
        gcode = self.printer.lookup_object('gcode')
        gcode.run_script_from_command(
            "SAVE_VARIABLE VARIABLE=%s VALUE=[%.4f,%.4f,%.4f]"
            % ((self.offset_name(number),) + tuple(new)))
        self.load_offsets()
        if self.tools_on() == [number] and old[2] is not None:
            change = self.change()
            applied = change is not None and change.head_z_offset()
            d = [b - a for a, b in zip(old, new)]
            if live and any(abs(v) > 1e-9 for v in d):
                gcode.run_script_from_command(
                    "SET_GCODE_OFFSET X_ADJUST=%.4f Y_ADJUST=%.4f"
                    " Z_ADJUST=%.4f MOVE=0" % tuple(d))
            if applied:
                # What the screens subtract to show the babystep alone
                change.applied_z = new[2]
        return old, new

    # The floor now
    def floor_for(self, number):
        return self.drops[number]

    def floor(self):
        """The lowest Z a move may end at now, or None (carriage empty)."""
        on = self.tools_on()
        if not on:
            return None
        return max(self.floor_for(n) for n in on)

    def z_homed(self):
        low, high = self.kin.limits[2]
        return low <= high

    @contextlib.contextmanager
    def zone_at(self, cx, cy, radius, min_z=None):
        """While open, moves that start and end within radius of cx, cy skip
        the floor and may go down to min_z (None: position_min, as ever)"""
        if not self.z_homed():
            raise self.printer.command_error(
                "%s: %s's zone needs Z homed" % (self.NAME, self.FEATURE))
        if self.zone is not None:
            raise self.printer.command_error(
                "%s: %s's zone is already open"
                % (self.NAME, self.FEATURE))
        low, high = self.kin.limits[2]
        self.zone = (cx, cy, radius, low)
        if min_z is not None:
            self.kin.limits[2] = (min(min_z, low), high)
        try:
            yield
        finally:
            self.zone = None
            # Still homed (a shutdown or motors off clears it): the
            # configured minimum back
            if self.z_homed() and min_z is not None:
                self.kin.limits[2] = (low, self.kin.limits[2][1])

    def _in_zone(self, pos):
        cx, cy, radius, low = self.zone
        return math.hypot(pos[0] - cx, pos[1] - cy) <= radius

    def _dip(self, pos):
        """How far the plate lies below Z homing's spot at pos, by the bed
        mesh in use (0: none in use, or no lower): the nozzle meets it that
        much later"""
        mesh = self.printer.lookup_object('bed_mesh', None)
        z_mesh = getattr(mesh, 'z_mesh', None)
        if z_mesh is None:
            return 0.
        return min(max(-z_mesh.calc_z(pos[0], pos[1]), 0.), MESH_MAX)

    def _check_move(self, move):
        if self.z_homed():
            inside = False
            if self.zone is not None:
                inside = (self._in_zone(move.start_pos)
                          and self._in_zone(move.end_pos))
                low = self.zone[3]
                if not inside and move.end_pos[2] < low - 0.000001:
                    raise move.move_error(
                        "Move out of range: Z %.3f is below Z %.3f away from"
                        " %s" % (move.end_pos[2], low, self.FEATURE))
            floor = None if inside or self.exempt(move) else self.floor()
            if (floor is not None and move.end_pos[2] < floor - 0.000001
                    and move.end_pos[2] < floor - 0.000001
                    - self._dip(move.end_pos)):
                raise move.move_error(
                    "Move out of range: Z %.3f is below the floor %.3f%s"
                    % (move.end_pos[2], floor, self.floor_says()))
        self._orig_check_move(move)

    def get_status(self, eventtime=None):
        floor = self.floor()
        return {'floor': floor if floor is not None else 0.,
                'active': floor is not None,
                # Each tool's height (where its nozzle meets the bed), the
                # floor's where none is known
                'drops': list(self.drops),
                # One value per tool now: nothing on top of the height. The
                # screen's paper-test page (HelixScreen patch 0132) still
                # reads drops + z_offsets as the height
                'z_offsets': [0.] * self.tools,
                'xy_offsets': [o[:2] for o in self.offsets],
                'offsets': [list(o) for o in self.offsets],
                'sources': list(self.sources)}

    cmd_NOZZLE_FLOOR_help = ("Report where each tool's nozzle meets the bed"
                             " and the Z floor now")

    def cmd_NOZZLE_FLOOR(self, gcmd):
        self.load_offsets()
        lines = ["T%d: drop %.3f mm (%s)" % (n, self.drops[n],
                                             self.sources[n])
                 for n in range(self.tools)]
        floor = self.floor()
        if floor is None:
            lines.append("carriage empty: no floor (Z limits as configured)")
        else:
            lines.append("floor now: Z %.3f (%s on the carriage)"
                         % (floor, ", ".join("T%d" % n
                                             for n in self.tools_on())))
        gcmd.respond_info("\n".join(lines))

    def _mounted(self, gcmd, name):
        on = self.tools_on()
        if len(on) != 1:
            raise gcmd.error("%s: %s on the carriage: name the tool with T="
                             % (name, "no tool" if not on else
                                " and ".join("T%d" % n for n in on)))
        return on[0]

    def _tool(self, gcmd, name):
        if gcmd.get('T', None) is None:
            return self._mounted(gcmd, name)
        return gcmd.get_int('T', minval=0, maxval=self.tools - 1)

    cmd_KILN_Z_OFFSET_help = ("Report, set, adjust or save each tool's"
                              " nozzle height (its Z offset)")

    def cmd_KILN_Z_OFFSET(self, gcmd):
        name = "KILN_Z_OFFSET"
        self.load_offsets()
        set_v = gcmd.get_float('SET', None)
        adjust = gcmd.get_float('ADJUST', None)
        save = gcmd.get_int('SAVE', 0, minval=0, maxval=1)
        if (set_v is not None) + (adjust is not None) + save > 1:
            raise gcmd.error("%s: one of SET=, ADJUST= or SAVE=1" % (name,))
        if gcmd.get_int('ALL', 0, minval=0, maxval=1):
            self._adjust_all(gcmd, name, adjust, set_v is not None or save)
            return
        if set_v is None and adjust is None and not save:
            if gcmd.get('T', None) is not None:
                raise gcmd.error("%s: T= with SET=, ADJUST= or SAVE=1"
                                 % (name,))
            on = self.tools_on()
            lines = []
            for n in range(self.tools):
                z = self.offsets[n][2]
                lines.append("T%d: %s%s" % (
                    n, "no nozzle height yet" if z is None else
                    "nozzle height Z %.3f (%s)" % (z, self.sources[n]),
                    " (on the carriage)" if n in on else ""))
            lines.append("heights allowed: %.1f..%.1f mm"
                         % (self.min_drop, self.max_drop))
            gcmd.respond_info("\n".join(lines))
            return
        if save:
            if gcmd.get('T', None) is not None:
                raise gcmd.error("%s: SAVE=1 saves the tool on the carriage;"
                                 " no T=" % (name,))
            number = self._mounted(gcmd, name)
            if self.offsets[number][2] is None:
                raise gcmd.error("%s: T%d has no nozzle height yet"
                                 % (name, number))
            live = self.printer.lookup_object('gcode_move').get_status()[
                'homing_origin'][2]
            # The live offset is the saved height applied at the pick-up
            # plus any babystep since: saved as the height, nothing to apply
            self.set_tool_offset(number, z=live, what=name, live=False)
            gcmd.respond_info("%s: T%d nozzle height Z %.3f saved (the live"
                              " Z offset)" % (name, number, live))
            return
        number = self._tool(gcmd, name)
        old = self.offsets[number][2]
        if set_v is None and old is None:
            raise gcmd.error("%s: T%d has no nozzle height yet: SET= it"
                             % (name, number))
        value = set_v if set_v is not None else old + adjust
        self.set_tool_offset(number, z=value, what=name)
        gcmd.respond_info("%s: T%d nozzle height Z %.3f saved%s" % (
            name, number, value, " (was %.3f)" % (old,)
            if old is not None else ""))

    def _adjust_all(self, gcmd, name, adjust, other):
        """The bed is higher or lower than Z homing says: every nozzle's
        height by the same step. All checked before the first is saved"""
        if adjust is None or other or gcmd.get('T', None) is not None:
            raise gcmd.error("%s: ALL=1 takes ADJUST=<mm> alone (the bed's"
                             " height, the same for every tool)" % (name,))
        if abs(adjust) > ALL_MAX + 1e-9:
            raise gcmd.error("%s: ALL=1 ADJUST=%.3f is more than %.1f mm,"
                             " nothing saved: calibrate the nozzle heights"
                             " again" % (name, adjust, ALL_MAX))
        new = {n: o[2] + adjust for n, o in enumerate(self.offsets)
               if o[2] is not None}
        if not new:
            raise gcmd.error("%s: no tool has a nozzle height yet" % (name,))
        for n, z in new.items():
            if not self.drop_ok(z):
                raise gcmd.error("%s: T%d height Z %.3f outside %.1f..%.1f"
                                 " mm, nothing saved" % (
                                     name, n, z, self.min_drop,
                                     self.max_drop))
        for n, z in sorted(new.items()):
            self.set_tool_offset(n, z=z, what=name)
        gcmd.respond_info("%s: bed height, all tools by %+.3f mm: %s saved" % (
            name, adjust, ", ".join("T%d %.3f" % v
                                    for v in sorted(new.items()))))

    cmd_KILN_XY_OFFSET_help = ("Report, set or adjust each tool's X/Y offset"
                               " from T0")

    def cmd_KILN_XY_OFFSET(self, gcmd):
        name = "KILN_XY_OFFSET"
        self.load_offsets()
        vals = {k: gcmd.get_float(k, None)
                for k in ('X', 'Y', 'ADJUST_X', 'ADJUST_Y')}
        if (vals['X'] is not None and vals['ADJUST_X'] is not None) or (
                vals['Y'] is not None and vals['ADJUST_Y'] is not None):
            raise gcmd.error("%s: X= or ADJUST_X= (Y= or ADJUST_Y=), not"
                             " both" % (name,))
        if all(v is None for v in vals.values()):
            if gcmd.get('T', None) is not None:
                raise gcmd.error("%s: T= with X=, Y=, ADJUST_X= or ADJUST_Y="
                                 % (name,))
            on = self.tools_on()
            lines = ["T%d: X %+.3f Y %+.3f (%s)%s" % (
                n, self.offsets[n][0], self.offsets[n][1], self.sources[n],
                " (on the carriage)" if n in on else "")
                for n in range(self.tools)]
            lines.append("offsets allowed: +-%.1f mm" % (self.xy_offset_max,))
            gcmd.respond_info("\n".join(lines))
            return
        number = self._tool(gcmd, name)
        ox, oy = self.offsets[number][:2]
        nx = vals['X'] if vals['X'] is not None else ox + (
            vals['ADJUST_X'] or 0.)
        ny = vals['Y'] if vals['Y'] is not None else oy + (
            vals['ADJUST_Y'] or 0.)
        self.set_tool_offset(number, x=nx, y=ny, what=name)
        gcmd.respond_info("%s: T%d offset X %+.3f Y %+.3f mm saved"
                          % (name, number, nx, ny))
