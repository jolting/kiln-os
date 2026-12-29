#!/usr/bin/env python3
"""The guard that keeps every move but a tool change's out of the docks
(klipper/common/extras/kiln_dock_zone.py), on a stand-in toolhead: the
Creator 5's docks at the far end of X, the same printer turned so that its
docks lie along Y or the other way round (the same answers to the same moves
in the other words), and the Sovol M1D's behind the bed. Homing: the axis
that leaves a dock first.

usage: python3 tools/test_kiln_dock_zone.py
"""
import importlib
import logging
import os
import random
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
extras = types.ModuleType("extras")
extras.__path__ = [os.path.join(ROOT, "klipper", d, "extras")
                   for d in ("common", "creator5")]
sys.modules["extras"] = extras
kz = importlib.import_module("extras.kiln_dock_zone")
c5 = importlib.import_module("extras.creator5_dock_zone")
logging.disable(logging.CRITICAL)
fails = 0


def check(name, ok):
    global fails
    print("%s %s" % ("ok  " if ok else "FAIL", name))
    fails += not ok


class Err(Exception):
    pass


class Config:
    error = Err

    def __init__(self, printer, **options):
        self.printer, self.options = printer, options

    def get_printer(self):
        return self.printer

    def get(self, name, default=None):
        return self.options.get(name, default)

    def getfloat(self, name, default=None, **kw):
        return float(self.options.get(name, default))


class Rail:
    def __init__(self, name, lo, hi, positive=False):
        self.name, self.span, self.positive = name, (lo, hi), positive

    def get_range(self):
        return self.span

    def get_name(self):
        return self.name

    def get_homing_info(self):
        return types.SimpleNamespace(positive_dir=self.positive)


class GCmd:
    def __init__(self, params):
        self.params = params

    def get(self, name, default=None):
        return self.params.get(name, default)


class Printer:
    """Printer, toolhead, kinematics and G-code in one"""
    command_error = config_error = Err

    def __init__(self, x=(-5., 310.), y=(-5., 257.), positive=(False, False)):
        self.rails = [Rail('stepper_x', *x, positive=positive[0]),
                      Rail('stepper_y', *y, positive=positive[1]),
                      Rail('stepper_z', 0., 260.)]
        self.limits = [r.get_range() for r in self.rails]
        self.pos, self.handlers, self.homed = [100., 100., 20., 0.], {}, []
        self.objects = {'toolhead': self, 'gcode': self}
        self.G28 = self._home

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def register_event_handler(self, event, cb):
        self.handlers[event] = cb

    def get_kinematics(self):
        return self

    def get_position(self):
        return list(self.pos)

    def check_move(self, move):
        pass

    def register_command(self, name, cb, desc=None):
        old, self.G28 = self.G28, cb
        return old

    def create_gcode_command(self, name, line, params):
        return GCmd(params)

    def _home(self, gcmd):
        # As Klipper: X, then Y; each homing announces itself
        axes = [a for a in 'XYZ' if gcmd.get(a) is not None] or list('XYZ')
        for a in axes:
            i = 'XYZ'.index(a)
            self.handlers["homing:home_rails_begin"](types.SimpleNamespace(
                get_axes=lambda i=i: [i]), [self.rails[i]])
            self.homed.append(a)
            self.limits[i] = self.rails[i].get_range()
            self.pos[i] = 0.
            self.handlers["homing:home_rails_end"]()


class Move:
    def __init__(self, p0, p1):
        self.start_pos, self.end_pos = p0, p1
        self.accel, self.speed = 1000., None

    def limit_speed(self, speed, accel):
        self.speed = speed

    @staticmethod
    def move_error(msg):
        return Err(msg)


def zone(module, printer, **options):
    z = module.load_config(Config(printer, **options))
    printer.handlers["klippy:connect"]()
    return z


def ask(printer, p0, p1):
    """What a move gets: the speed it is held to (None: its own), or the
    error"""
    move = Move(tuple(p0) + (20., 0.), tuple(p1) + (20., 0.))
    try:
        printer.check_move(move)
    except Err as e:
        return str(e)
    return move.speed


def refused(call, *args):
    try:
        call(*args)
    except Err as e:
        return str(e)
    return None


# --- The Creator 5's own ---------------------------------------------------
BOXES = ((256., -10., 400., 255.), (276., 240., 400., 270.))
p = Printer()
z = zone(c5, p)
check("Creator 5: its docks' area", z.boxes == BOXES and z.front == 256.)
check("a print's moves pass", ask(p, (10., 10.), (250., 250.)) is None)
check("along the front edge passes", ask(p, (256., 0.), (256., 250.)) is None)
check("to the purge spot passes", ask(p, (250., 255.), (274., 255.)) is None)
for name, p0, p1 in (("into a dock", (250., 105.), (297., 105.)),
                     ("across the docks", (250., 10.), (262., 250.)),
                     ("behind the purge spot", (274., 255.), (290., 262.)),
                     ("out diagonally", (297., 105.), (250., 100.)),
                     ("out through the row", (297., 105.), (297., 10.))):
    err = ask(p, p0, p1)
    check("refused: %s (%s)" % (name, err), "tool docks' area" in str(err))
check("straight out of a dock: at 20 mm/s",
      ask(p, (297., 105.), (250., 105.)) == 20.)
with z.tool_change():
    ok = ask(p, (250., 105.), (297., 105.)) is None
check("the tool change goes in, nobody after it", ok and "docks' area" in str(
    ask(p, (250., 105.), (297., 105.))))

# --- Turned, mirrored: the same answers ------------------------------------
# (docks_at, the point there for a point of the Creator 5's)
TURNED = {
    'x+': lambda x, y: (x, y),
    'x-': lambda x, y: (-x, y),
    'y+': lambda x, y: (y, x),
    'y-': lambda x, y: (y, -x),
}
rng = random.Random(5)


def turn_box(turn, b):
    (x0, y0), (x1, y1) = turn(b[0], b[1]), turn(b[2], b[3])
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def spot():
    """Often on or near an edge"""
    return (rng.choice([rng.uniform(-5., 310.), 250., 256., 256.5, 276.,
                        297.]),
            rng.choice([rng.uniform(-5., 257.), 240., 255., 256., 105.]))


for at, turn in TURNED.items():
    lo, hi = turn(-5., -5.), turn(310., 257.)
    spans = [tuple(sorted(v)) for v in zip(lo, hi)]
    away = at[1] == '-'
    p2 = Printer(spans[0], spans[1],
                 (away and at[0] == 'x', away and at[0] == 'y'))
    z2 = zone(kz, p2, docks_at=at, keep_out="\n".join(
        "%g, %g, %g, %g" % turn_box(turn, b) for b in BOXES))
    bad, seen = [], {'passes': 0, 'refused': 0, 'slowly': 0}
    for i in range(20000):
        a, b = spot(), spot()
        if i % 3 == 0:
            b = (b[0], a[1])
        elif i % 3 == 1:
            b = (a[0], b[1])
        # X or Y not homed, now and then
        off = rng.choice([None] * 6 + [0, 1])
        for q, axis in ((p, off), (p2, off if off is None or at[0] == 'x'
                                   else 1 - off)):
            q.limits = [r.get_range() for r in q.rails]
            if axis is not None:
                q.limits[axis] = (1., -1.)
        homing = rng.random() < .1
        z.homing = z2.homing = homing
        one, two = ask(p, a, b), ask(p2, turn(*a), turn(*b))
        kind = [v if v is None or v == 20. else "refused" for v in (one, two)]
        seen['passes' if one is None else 'slowly' if one == 20.
             else 'refused'] += 1
        if kind[0] != kind[1]:
            bad.append((a, b, off, one, two))
    z.homing = False
    p.limits = [r.get_range() for r in p.rails]
    check("docks at %s: 20000 moves as at x+ %s %s" % (at, seen, bad[:2]),
          not bad and min(seen.values()) > 200)

# --- Homing ----------------------------------------------------------------
unhomed = (1., -1.)
p = Printer()
z = zone(c5, p)
p.limits[0] = unhomed
err = refused(p.G28, GCmd({'Y': '0'}))
check("Creator 5: G28 Y with X unhomed: refused, nothing homed (%s)" % (err,),
      err and "G28 X first" in err and not p.homed)
p.G28(GCmd({'X': '0', 'Y': '0'}))
check("G28 X Y: X, then Y, as Klipper", p.homed == ['X', 'Y'])
p.homed, p.pos[0] = [], 297.
err = refused(p.G28, GCmd({'Y': '0'}))
check("G28 Y with the head in a dock: refused (%s)" % (err,),
      err and "straight along -X" in err and not p.homed)
z.homing = True
check("X homing's first move, from past its end, passes",
      ask(p, (467., 105.), (0., 105.)) is None)
check("... nothing else from there", "docks" in str(
    ask(p, (467., 105.), (0., 100.))))

M1D = {'docks_at': "y+", 'keep_out': "-50, 305, 450, 450"}
p = Printer(x=(-13., 304.), y=(-1., 360.))
z = zone(kz, p, **M1D)
check("M1D: the whole bed is free",
      ask(p, (0., 0.), (304., 305.)) is None)
err = ask(p, (55.5, 300.), (55.5, 357.25))
check("M1D: into a dock refused (%s)" % (err,), "docks' area" in str(err))
check("M1D: straight out along -Y, slowly",
      ask(p, (55.5, 357.25), (55.5, 300.)) == 20.)
check("M1D: from dock to dock refused", "docks' area" in str(
    ask(p, (55.5, 357.25), (97.5, 357.25))))
p.limits[0] = p.limits[1] = unhomed
err = refused(p.G28, GCmd({'X': '0'}))
check("M1D: G28 X with Y unhomed: refused (%s)" % (err,),
      err and "G28 Y first" in err and not p.homed)
p.G28(GCmd({'X': '0', 'Y': '0'}))
check("M1D: G28 X Y homes Y first, out of a dock", p.homed == ['Y', 'X'])
p.limits[0] = p.limits[1] = unhomed
p.homed, p.rails[0].name = [], 'dual_carriage'
err = refused(p._home, GCmd({'X': '0'}))
check("M1D: X of the second carriage, homed some other way: refused as it"
      " starts (%s)" % (err,), err and not p.homed)

# --- The config --------------------------------------------------------------
for name, printer, options, words in (
        ("no docks_at", {}, {'keep_out': "1, 1, 2, 2"}, "docks_at"),
        ("no keep_out", {}, {'docks_at': "y+"}, "keep_out"),
        ("a wrong docks_at", {}, dict(M1D, docks_at="z+"), "docks_at"),
        ("a box inside out", {}, dict(M1D, keep_out="5, 5, 1, 9"),
         "keep_out"),
        ("an axis that homes into the docks", {'positive': (False, True)},
         M1D, "homes towards the docks")):
    err = refused(lambda: zone(kz, Printer(**printer), **options))
    check("%s: refused at the start (%s)" % (name, err), err and words in err)
p = Printer()
p.objects['changer'] = types.SimpleNamespace(dock_lane=lambda: 310.)
err = refused(lambda: zone(kz, p, changer='changer', **M1D))
check("the changer's lane inside the area: refused (%s)" % (err,),
      err and "lane" in err)
check("covers(): a dock outside is named", "T2's dock" in str(z.covers(
    {1: (55.5, 357.), 2: (97.5, 300.)})) and z.covers(
        {1: (55.5, 357.)}) is None)

print("%d failed" % (fails,) if fails else "all passed")
sys.exit(1 if fails else 0)
