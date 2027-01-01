# What happens when the enclosure is opened: each door (and the lid) has its
# own setting, the owner's choice
#
# For any printer with switches on its enclosure: only this section and the
# [gcode_button]s (an analog one works too).
#
# [kiln_doors]
# doors: door_front: Front door, door_top: Lid
#                         # the [gcode_button]s and their names. Pressed is
#                         # shut; "!door_front: ..." for one that is open then
# #default: beep          # the action of a door nobody has set
# #idle_time: 600        # s it waits for a door with the heaters on
# #variable: kiln_doors   # save_variables key: {'door_front': 'pause'}
#
# KILN_DOORS                              the settings and what is open
# KILN_DOORS DOOR=<button> ACTION=<action>   set and save one
# Actions:
#   none   nothing
#   beep   a message on the screen and a beep
#   pause  that, and a print pauses. While it is open nothing moves X, Y or Z
#   hold   as pause, but the head stays where the print stopped (Klipper's own
#          pause, without the printer's park). The hot nozzle rests on the
#          part: it can leave a mark
#   stop   as pause, but opening it while something is hot or moves shuts the
#          printer down (as M112: motors and heaters off, the print is lost)
#
# With a door open (pause, hold, stop):
# - nothing new begins: a print's start, RESUME, G28, the paper test's steps
#   and moves by hand are refused;
# - what runs already waits at its next move and goes on once the door is
#   shut, whatever it is: a tool change, a calibration, a print's start, a
#   clean-up. It is never broken off halfway (a tool half locked in its dock,
#   a nozzle left in the bowl). Abort and Cancel put the heaters off at once;
#   their clean-up needs the door shut;
# - a homing or probing move stops on its way and does the rest later, its
#   endstop armed all the time;
# - after idle_time the heaters go off, and what waited ends once it is shut.
# Filament can still be moved.
#
# Only the opening acts. A door that was open before is only in the way of
# motion, so nobody is paused or stopped by a lid that is off on purpose. And
# while a guided run has its owner do something by hand (clean a nozzle, lift
# the plate) opening never stops the printer.
#
# This runs in the printer's software and needs it, its boards and a switch
# to work. Moves that Klipper has planned already are still made (at most the
# long one under way). It is a setting for how the printer is used, not a
# guard.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging
import re

ACTIONS = ("none", "beep", "pause", "hold", "stop")
MOTION = ("pause", "hold", "stop")      # must be shut for anything to move
POLL = .05              # s
SETTLE = 3.             # s after ready: the boards report their switches
SHUT_FOR = 1.           # s a switch must say so before a door counts as shut
GATED = ("SDCARD_PRINT_FILE", "RESUME", "G28", "STEPPER_BUZZ", "FORCE_MOVE")
# (Klipper's paper test: a move that fails would end it)
PAPER = ("TESTZ", "ACCEPT")
# What goes on by itself once the door is shut: no pause on top
ENDS = ("PRINT_START", "PRINT_END", "CANCEL_PRINT")
GRACE = 2.              # s a print's line may go on before PAUSE must have it
# s: a travel after a travel this long waits for the other's end, so a door
# opened meanwhile still holds it (a print's own lines: only after long ones)
LONG, SHORT = 1., .2
HEATED = 5.             # C a nozzle may be short of its target and print
PLAIN = re.compile(rb"\s*G0*[0123]\b", re.I)


class FirstOf:
    """A drip move's completion that a door can end too"""
    def __init__(self, reactor, completion):
        self.reactor, self.completion = reactor, completion
        self.cut = False

    def test(self):
        return self.cut or self.completion.test()

    def wait(self, waketime=None, waketime_result=None):
        while not self.test():
            until = self.reactor.monotonic() + POLL
            last = waketime is not None and waketime <= until
            # (always a real wait, however short: others run meanwhile)
            self.completion.wait(waketime if last else until)
            if last and not self.test():
                return waketime_result
        return self.completion.wait(self.reactor.NOW)


class KilnDoors:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.labels, self.shut = {}, {}
        for part in config.get('doors').split(','):
            name, _, label = part.partition(':')
            name = name.strip()
            shut = 'RELEASED' if name.startswith('!') else 'PRESSED'
            name = name.lstrip('!')
            self.labels[name] = label.strip() or name
            self.shut[name] = shut
        self.default = config.getchoice('default', {a: a for a in ACTIONS},
                                        'beep')
        self.variable = config.get('variable', 'kiln_doors')
        self.idle_time = config.getfloat('idle_time', 600., above=0.)
        self.actions = {n: self.default for n in self.labels}
        self.buttons = {}
        self.open = {n: False for n in self.labels}
        self.known = False      # the switches have been reported
        self.pausing = False    # PAUSE runs, or is on its way
        self.held = None        # paused in place: (heater, its target)
        self.grace = 0.
        self.plain = False      # ... and the file's line is a plain move
        self.waiting = ''
        self.parking = 0        # PAUSE runs, whoever asked for it
        self.ending = 0         # one of ENDS runs
        self.begun = False      # a command ran when a door was opened
        self.finishing = 0      # must_finish()
        self.expired = False    # waited longer than idle_time
        self.shut_since = {}
        self.drip = None        # the homing move under way
        self.long = None        # the direction of a long travel before
        self.orig_check_move = self.orig_drip_move = None
        self.printer.load_object(config, 'save_variables')
        self.gcode.register_command('KILN_DOORS', self.cmd_KILN_DOORS,
                                    desc=self.cmd_KILN_DOORS_help)
        self.printer.register_event_handler('klippy:connect', self._connect)
        self.printer.register_event_handler('klippy:ready', self._ready)

    def _connect(self):
        for name in self.labels:
            self.buttons[name] = self.printer.lookup_object(
                'gcode_button ' + name)
        saved = self.printer.lookup_object('save_variables').get_status(
            None).get('variables', {}).get(self.variable)
        if isinstance(saved, dict):
            for name, action in saved.items():
                if name in self.actions and action in ACTIONS:
                    self.actions[name] = action
        toolhead = self.printer.lookup_object('toolhead')
        kin = toolhead.get_kinematics()
        self.orig_check_move = kin.check_move
        kin.check_move = self._check_move
        self.orig_drip_move = toolhead.drip_move
        toolhead.drip_move = self._drip_move
        # The paper test's commands come and go with it
        self.orig_register = self.gcode.register_command
        self.gcode.register_command = self._register

    def _ready(self):
        # (now every macro has its name)
        for cmds, wrap in ((GATED, self._gated), (ENDS, self._ends),
                           (("PAUSE",), self._parks)):
            for cmd in cmds:
                base = self.orig_register(cmd, None)
                if base is not None:
                    self.orig_register(
                        cmd, lambda gcmd, c=cmd, b=base, w=wrap: w(c, b, gcmd),
                        desc=self.gcode.gcode_help.get(cmd))
        self.reactor.register_timer(self._poll,
                                    self.reactor.monotonic() + SETTLE)

    def _register(self, cmd, func, *args, **kw):
        if func is not None and cmd in PAPER:
            base = func

            def func(gcmd):
                self.refuse(gcmd.error, cmd)
                base(gcmd)
        elif func is not None and cmd == "ABORT":
            end = func

            def func(gcmd):
                self.begun = True   # (the lift after it waits for the door)
                end(gcmd)
        return self.orig_register(cmd, func, *args, **kw)

    def refuse(self, error, what):
        if self.blocking():
            raise error("%s: %s first (Settings, Safety & Alerts)" % (
                what, self._close(self.blocking()).lower()))

    def _gated(self, cmd, base, gcmd):
        # (inside what runs already they wait, as every move)
        if self.blocking() and not self._runs_on():
            self.refuse(gcmd.error, "Print not started"
                        if cmd == 'SDCARD_PRINT_FILE' else cmd)
        if cmd in ("STEPPER_BUZZ", "FORCE_MOVE"):
            self.wait_shut()
        if cmd == 'RESUME':
            self._heat_back()
        elif cmd == 'SDCARD_PRINT_FILE':
            self.held = None
        base(gcmd)

    def _ends(self, cmd, base, gcmd):
        self.ending += 1
        self.held = None
        try:
            base(gcmd)
        finally:
            self.ending -= 1

    def _parks(self, cmd, base, gcmd):
        # A pause on its way to its park gets there
        self.held = None
        go = not self.blocking() or self._print_state() == 'printing'
        self.parking += go
        try:
            base(gcmd)
        finally:
            self.parking -= go

    # The switches
    def _poll(self, eventtime):
        opened, closed = [], []
        for name, button in self.buttons.items():
            if button.get_status(eventtime)['state'] != self.shut[name]:
                self.shut_since[name] = None
                if not self.open[name]:
                    self.open[name] = True
                    opened.append(name)
            elif self.open[name]:
                # (a switch bounces while a door is pushed shut)
                if self.shut_since.get(name) is None:
                    self.shut_since[name] = eventtime
                if (eventtime - self.shut_since[name] >= SHUT_FOR
                        or not self.known):
                    self.open[name] = False
                    closed.append(name)
        if not self.gcode.get_mutex().test():
            # Nothing runs: the next command is a new one
            self.begun = self.expired = False
        if self.known:
            for name in opened:
                self._opened(name, eventtime)
            for name in closed:
                if self.actions[name] != 'none':
                    self.reactor.register_callback(
                        lambda e, t="%s closed" % (self.labels[name],):
                        self.gcode.respond_info(t))
        self.known = True
        return eventtime + POLL

    def _opened(self, name, eventtime):
        action, label = self.actions[name], self.labels[name]
        if action == 'none':
            return
        logging.info("kiln_doors: %s opened (%s)", label, action)
        if action in MOTION:
            self.begun = self.begun or self.gcode.get_mutex().test()
        if (action == 'stop' and not self._hands_in()
                and self._active(eventtime)):
            self.printer.invoke_shutdown(
                "%s opened: the printer was stopped, as set for it (Settings,"
                " Safety & Alerts). FIRMWARE_RESTART once it is shut" % (label,))
            return
        if action in MOTION:
            if self.drip is not None:
                self.drip.cut = True
            if self._print_state() == 'printing' and not self.ending:
                self._pause(park=action != 'hold')
        self.reactor.register_callback(lambda e: self._notify(label))

    def _notify(self, label):
        self.gcode.respond_raw("// action:notify %s opened" % (label,))
        if self.printer.lookup_object('kiln_sound', None) is not None:
            # (not behind a running macro's lock)
            self._run("M300 S2000 P200")

    def _run(self, script):
        try:
            self.gcode.run_script(script)
        except self.printer.command_error:
            logging.exception("kiln_doors: %s", script)

    def _hold_print(self):
        # Klipper's pause itself: PAUSE may be a macro that parks
        pr = self.printer.lookup_object('pause_resume')
        with self.gcode.get_mutex():
            pr.cmd_PAUSE(self.gcode.create_gcode_command("PAUSE", "PAUSE", {}))
        heater = self.printer.lookup_object('toolhead').get_extruder()
        heater = getattr(heater, 'get_heater', lambda: None)()
        if heater is not None:
            self.held = (heater, heater.get_temp(self.reactor.monotonic())[1])

    def _heat_back(self):
        """RESUME after a pause in place: no macro has parked the head, so
        none heats the nozzle up again before the print goes on"""
        held, self.held = self.held, None
        if held is None or not self.printer.lookup_object(
                'pause_resume').get_status(None)['is_paused']:
            return
        if any(a not in self.printer.lookup_object('toolhead').get_status(
                self.reactor.monotonic())['homed_axes'] for a in 'xyz'):
            return      # the motors went off: it can't go on, hot or cold
        heater, was = held
        temp, target = heater.get_temp(self.reactor.monotonic())
        target = max(target, was)
        if target > 0. and temp < target - HEATED:
            self.gcode.respond_info("Resume: heating the nozzle back to %.0f C"
                                    % (target,))
            self.held = held        # (until it went on: an error, a stop)
            self.printer.lookup_object('heaters').set_temperature(
                heater, target, wait=True)
            self.held = None

    def _pause(self, park):
        if self.pausing:
            return
        self.pausing = True
        self.grace = self.reactor.monotonic() + GRACE
        self.plain = self._plain_line()

        def pause(eventtime):
            try:
                # The file stops at its next line; PAUSE waits for a macro
                # that runs, whose moves wait for the door (_check_move)
                self.printer.lookup_object('pause_resume').send_pause_command()
                self.grace = self.reactor.monotonic() + GRACE
                if park:
                    self._run("PAUSE")
                else:
                    self._hold_print()
            finally:
                self.pausing = False
        self.reactor.register_callback(pause)

    def _plain_line(self):
        """Is the file's line that runs now a single move?"""
        sd = self.printer.lookup_object('virtual_sdcard', None)
        path = sd.file_path() if sd is not None and sd.is_active() else None
        if path is None:
            return False
        try:
            with open(path, 'rb') as f:
                f.seek(sd.file_position)
                return PLAIN.match(f.read(16)) is not None
        except OSError:
            return False

    # What is going on
    def _print_state(self):
        stats = self.printer.lookup_object('print_stats', None)
        return stats.get_status(self.reactor.monotonic())['state'] \
            if stats is not None else ''

    def _setup(self):
        setup = self.printer.lookup_object('kiln_setup', None)
        return setup, getattr(setup, 'state', '')

    def _hands_in(self):
        """Something is done by hand right now: a guided run asks for it, or
        a paper test is open"""
        setup, state = self._setup()
        return (state == 'waiting_user' or self._paper()
                or getattr(setup, 'hands_in', False) is True)

    def _paper(self):
        probe = self.printer.lookup_object('manual_probe', None)
        return probe is not None and probe.get_status(None)['is_active']

    def _active(self, eventtime):
        heaters = self.printer.lookup_object('heaters')
        for name in heaters.get_status(eventtime)['available_heaters']:
            if heaters.lookup_heater(name).get_temp(eventtime)[1] > 0.:
                return True
        if self.drip is not None or self.begun:
            # (print_time stands still in a homing move; what runs can be
            # between two of its moves)
            return True
        toolhead = self.printer.lookup_object('toolhead')
        print_time, est, empty = toolhead.check_busy(eventtime)
        return not empty or print_time > est

    def blocking(self):
        """The names of the open doors that must be shut for motion"""
        if not self.known:
            return []
        return [self.labels[n] for n in self.labels if self.open[n]
                and self.actions[n] in MOTION]

    @staticmethod
    def _close(names):
        return "Close the %s" % (" and the ".join(n.lower() for n in names),)

    # Motion
    def _check_move(self, move):
        if any(move.axes_d[:3]):
            if self.blocking() or (self.expired and self._runs_on()):
                self._hold()
            self._after_long(move)
        self.orig_check_move(move)

    def _after_long(self, move):
        """A travel after a long one (the bed all the way down, then X and Y)
        is planned near the end of that one only: a door opened meanwhile
        still holds it"""
        last, self.long = self.long, None
        if (move.min_move_t < SHORT or any(move.axes_d[3:])
                or not any(a in MOTION for a in self.actions.values())):
            return
        toolhead = self.printer.lookup_object('toolhead')
        if last is not None and sum(
                a * b for a, b in zip(last, move.axes_r[:3])) < .9:
            end = toolhead.get_last_move_time()
            while not self.printer.is_shutdown():
                now = self.reactor.monotonic()
                left = end - toolhead.mcu.estimated_print_time(now)
                if left < LONG / 2.:
                    break
                self.reactor.pause(now + min(.1, left - LONG / 2. + .01))
            if self.blocking():
                self._hold()
        if move.min_move_t > LONG or self.ending \
                or self._print_state() != 'printing':
            self.long = move.axes_r[:3]

    def _drip_move(self, newpos, speed, completion):
        """Klipper's homing and probing move, in parts when a door is opened"""
        toolhead = self.printer.lookup_object('toolhead')
        kin = toolhead.get_kinematics()
        check, first, start = kin.check_move, [], toolhead.get_position()

        def checked(move):
            # The whole move is checked before it starts. What is left of it
            # keeps its limits: its place can be a made-up one until the axis
            # is homed, which other checks (tool docks) can't judge
            if not first:
                check(move)
                first.append(move)
            else:
                move.limit_speed(first[0].max_cruise_v2 ** .5, first[0].accel)
        while True:
            drip = FirstOf(self.reactor, completion)
            if any(a != b for a, b in zip(newpos[:3],
                                          toolhead.get_position()[:3])):
                # (waits for the door here, not inside: only then it can be
                # cut short again)
                if self.blocking():
                    self._hold()
                self.drip = drip
            kin.check_move = checked
            try:
                self.orig_drip_move(newpos, speed, drip)
            finally:
                self.drip = None
                kin.check_move = check
            if not drip.cut or completion.test() or self.printer.is_shutdown():
                return
            # The motors stand: on from there, the endstops still armed
            toolhead.flush_step_generation()
            at = kin.calc_position({s.get_name(): s.get_commanded_position()
                                    for s in kin.get_steppers()})
            pos = toolhead.get_position()
            # (an axis that doesn't move keeps its place to the last digit)
            pos[:3] = [s if a is None or n == s else a
                       for a, n, s in zip(at, newpos, start)]
            toolhead.set_position(pos)
            logging.info("kiln_doors: a homing move held at %s", pos[:3])
            if not self.blocking():     # (shut again meanwhile)
                continue
            self._hold()

    def _may_go_on(self):
        """PAUSE's own park, and the end of the file's line before it"""
        if self.parking:
            return True
        pr = self.printer.lookup_object('pause_resume', None)
        return self.pausing and (self.plain
                                 or self.reactor.monotonic() < self.grace
                                 or (pr is not None and pr.is_paused))

    def _runs_on(self):
        """Is this part of something that ran when the door was opened (or
        runs for its owner)? It waits; a new command is refused"""
        setup, state = self._setup()
        return (self.begun or self.finishing > 0
                or state in ('running', 'waiting_user')
                or getattr(setup, 'steps_run', 0) > 0   # (its clean-up)
                or self._print_state() == 'printing')

    class _Finish:
        def __init__(self, doors):
            self.doors = doors

        def __enter__(self):
            self.doors.finishing += 1

        def __exit__(self, *args):
            self.doors.finishing -= 1

    def must_finish(self):
        """with doors.must_finish(): what may not end halfway, even after
        idle_time (a tool change)"""
        return self._Finish(self)

    def wait_shut(self):
        """Before something that moves without the toolhead (a tool's lock)"""
        if self.blocking():
            self._hold()

    def _hold(self):
        if self._may_go_on():
            return
        if not self._runs_on():
            raise self.printer.command_error(
                "%s first: nothing moves while it is open (Settings,"
                " Safety & Alerts)" % (self._close(self.blocking()),))
        if self.blocking():
            self._wait()
        if self.expired and not self.finishing:
            self.expired = False
            if self.pausing:
                return      # (the print pauses next, its heaters off)
            self._shaper_back()
            raise self.printer.command_error(
                "Stopped: a door was open for more than %.0f min, the heaters"
                " are off" % (self.idle_time / 60.,))

    def _wait(self):
        self.waiting = self._close(self.blocking())
        self.gcode.respond_raw("// action:notify %s to go on"
                               % (self.waiting,))
        logging.info("kiln_doors: waiting: %s", self.waiting)
        start = self.printer.lookup_object('kiln_print_start', None)
        watch = getattr(start, 'cancel_watch', None)
        setup = self._setup()[0]
        since, stopped = self.reactor.monotonic(), False
        try:
            while self.blocking() and not self._may_go_on():
                if self.printer.is_shutdown():
                    raise self.printer.command_error("Klipper shut down")
                if not stopped and (
                        getattr(setup, 'abort_requested', False) is True
                        or getattr(watch, 'active', False) is True):
                    # It ends as it would without a door, clean-up and all,
                    # once that can move
                    stopped = True
                    self._heaters_off()
                    self.waiting = self._close(self.blocking())
                    self.gcode.respond_raw(
                        "// action:notify Heaters off. %s to finish stopping"
                        % (self.waiting,))
                now = self.reactor.monotonic()
                if not self.expired and now > since + self.idle_time:
                    self.expired = True
                    if not stopped:
                        self._heaters_off()
                        self.gcode.respond_raw(
                            "// action:notify Heaters off: %s is still open"
                            % (" and ".join(self.blocking()),))
                self.reactor.pause(now + .1)
        finally:
            self.waiting = ''

    def _heaters_off(self):
        # (not as G-code: what waits has its lock)
        self.printer.lookup_object('heaters').turn_off_all_heaters()

    def _shaper_back(self):
        # Klipper's resonance test turns it off and back on at its end only
        shaper = self.printer.lookup_object('input_shaper', None)
        if shaper is not None:
            shaper.enable_shaping()

    cmd_KILN_DOORS_help = ("What opening a door does: DOOR= ACTION=none|beep|"
                           "pause|hold|stop")

    def cmd_KILN_DOORS(self, gcmd):
        door, action = gcmd.get('DOOR', None), gcmd.get('ACTION', None)
        if door is not None or action is not None:
            action = (action or '').lower()
            if door not in self.labels or action not in ACTIONS:
                raise gcmd.error("KILN_DOORS: DOOR=%s ACTION=%s" % (
                    "|".join(self.labels), "|".join(ACTIONS)))
            self.actions = dict(self.actions, **{door: action})
            self.gcode.run_script_from_command(
                'SAVE_VARIABLE VARIABLE=%s VALUE="%s"'
                % (self.variable, self.actions))
        gcmd.respond_info("\n".join("%s (%s): %s, %s" % (
            self.labels[n], n, self.actions[n],
            "open" if self.open[n] else "closed") for n in self.labels))

    def get_status(self, eventtime):
        return {'doors': {n: {'label': self.labels[n], 'open': self.open[n],
                              'action': self.actions[n]}
                          for n in self.labels},
                'blocking': self.blocking(), 'waiting': self.waiting}


def load_config(config):
    return KilnDoors(config)
