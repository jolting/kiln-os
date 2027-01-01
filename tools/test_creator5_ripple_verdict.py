#!/usr/bin/env python3
"""What the ripple calibration tells the owner at its end (klipper/creator5/
extras/creator5_ripple_calibrate.py): how much ripple went, and measuring
again when too little did. On stand-ins.

usage: python3 tools/test_creator5_ripple_verdict.py
"""
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("ripple", os.path.join(
    ROOT, "klipper", "creator5", "extras", "creator5_ripple_calibrate.py"))
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)
fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print("%s %s" % ("ok  " if ok else "FAIL", name))


check("most of it gone", rc.verdict(3400., 400.)
      == ("88 % less ripple than before", True))
check("too little gone", rc.verdict(3400., 2200.)
      == ("only 35 % less ripple than before", False))
check("nothing gone", rc.verdict(3400., 3400.)[1] is False)
check("smooth already", rc.verdict(500., 490.)
      == ("it was smooth already", True))
check("nothing to measure", rc.verdict(0., 0.)[1])
check("a little left of a little is fine", rc.verdict(1500., 900.)[1])


class Setup:
    """kiln_setup's side: the answers in turn"""
    def __init__(self, ripple, runs, answers):
        self.r, self.runs, self.answers = ripple, list(runs), list(answers)
        self.asked, self.end, self.saved, self.fail = [], None, False, None

    def ask(self, title, text, buttons):
        self.asked.append((title, "\n".join(text), [b[1] for b in buttons]))
        got = self.answers.pop(0)
        assert got in self.asked[-1][2], (title, got)
        return got

    def status(self, *a, **k):
        pass

    def run_gcode(self, script):
        if script == "MOTOR_RIPPLE_CALIBRATE HOLD=1":
            x, y = self.runs.pop(0)
            self.r.results = {'stepper_x': x, 'stepper_y': y}
            # as the real one: new terms in use, noted for Save
            for n in ('stepper_x', 'stepper_y'):
                m = self.r.printer.objects['creator5_motor ' + n]
                m.set_offset(7, 8, False)
                m.set_ripple(1, (9., 9.))
                m.set_ripple_schedule(2, ((30., 9., 9., 9., 9.),))
                self.r.hold[('creator5_motor ' + n, 'ripple_1')] = '9, 9'
            if self.fail:
                raise RuntimeError(self.fail)

    def result(self, text):
        self.end = text

    def step_done(self, text):
        pass

    def save_and_restart(self, text):
        self.saved = True


class Motor:
    """creator5_motor's side: the corrections in use"""
    def __init__(self, name, offset):
        self.stepper_name, self.sense_offset = name, offset
        self.learning = offset is None
        self.ripple = [(1., 2.), (0., 0.)]
        self.knots = [None, ((20., 1., 1., 1., 1.),)]

    def state(self):
        return (None if self.learning else self.sense_offset,
                list(self.ripple), list(self.knots))

    def read_offset(self):
        return 3, 4, True

    def set_offset(self, a, b, learn):
        self.learning = learn
        self.sense_offset = None if learn else (a, b)

    def set_ripple(self, k, term):
        self.ripple[k - 1], self.knots[k - 1] = term, None

    def set_ripple_schedule(self, k, schedule):
        self.knots[k - 1] = schedule


class Config(dict):
    def set(self, section, option, value):
        self[section, option] = value


class Printer:
    def __init__(self):
        self.objects = {'configfile': Config(),
                        'creator5_motor stepper_x':
                        Motor('stepper_x', (5, 6)),
                        'creator5_motor stepper_y': Motor('stepper_y', None)}

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def is_shutdown(self):
        return False


def go(runs, answers, fail=None):
    r = rc.RippleCalibrate.__new__(rc.RippleCalibrate)
    r.printer = Printer()
    r.results, r.hold = {}, None
    r.setup = s = Setup(r, runs, answers)
    s.fail, s.error = fail, None
    motors = [m for m in r.printer.objects.values() if isinstance(m, Motor)]
    before = [m.state() for m in motors]
    try:
        r._step({})
    except RuntimeError as e:
        s.error = str(e)
    s.pending = dict(r.printer.objects['configfile'])
    s.back = [m.state() for m in motors] == before
    return s


GOOD, BAD = (3400., 400.), (3400., 2200.)
s = go([(GOOD, GOOD)], ["ok", "save"])
check("a good run: says how much, saves", s.saved
      and "X motor: 88 % less" in s.asked[1][1]
      and "again" not in s.asked[1][2])
check("... the new terms noted for the restart, and in use",
      len(s.pending) == 2 and not s.back)
s = go([(BAD, GOOD), (GOOD, GOOD)], ["ok", "again", "save"])
check("a poor one offers to measure again first", s.saved
      and "only a little" in s.asked[1][0] and s.asked[1][2][0] == "again"
      and "only a little" not in s.asked[2][0])
s = go([(BAD, GOOD)], ["ok", "drop"])
check("... or not to keep it", not s.saved and s.end == "not kept")
check("... then nothing waits to be saved, the old terms are in use",
      not s.pending and s.back)
s = go([(GOOD, GOOD)], ["ok"], fail="Motor ripple: aborted")
check("aborted: the same, and the error goes on",
      s.error == "Motor ripple: aborted" and not s.pending and s.back)
print("%d failed" % fails if fails else "all passed")
raise SystemExit(bool(fails))
