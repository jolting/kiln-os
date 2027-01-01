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
# #variable: kiln_doors   # save_variables key: {'door_front': 'pause'}
#
# KILN_DOORS                              the settings and what is open
# KILN_DOORS DOOR=<button> ACTION=<action>   set and save one
# A print's start, RESUME and G28 are checked before they begin (a homing move
# stopped on its way loses the position), whatever macros a printer has for
# them. A cancel's park has to ask: printer.kiln_doors.blocking not empty,
# the head stays.
# Actions:
#   none   nothing
#   beep   a message on the screen and a beep
#   pause  that, and a print pauses. While it is open nothing moves X, Y or Z:
#          a guided run or a print start waits until it is shut, RESUME and
#          moves by hand are refused. Filament can still be moved
#   hold   as pause, but the head stays where the print stopped (Klipper's own
#          pause, without the printer's park). The hot nozzle rests on the
#          part: it can leave a mark
#   stop   as pause, but opening it while something is hot or moves shuts the
#          printer down (as M112: motors and heaters off, the print is lost)
#
# Only the opening acts. A door that was open before is only in the way of
# motion (pause, hold, stop), so nobody is paused or stopped by a lid that is off
# on purpose. And while a guided run asks its owner to do something by hand
# (clean a nozzle, lift the plate) opening never stops the printer: the run
# goes on once the door is shut again.
#
# This runs in the printer's software and needs it, its boards and a switch
# to work. A pause takes as long as Klipper needs for the moves it has
# planned. It is a setting for how the printer is used, not a guard.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging

ACTIONS = ("none", "beep", "pause", "hold", "stop")
MOTION = ("pause", "hold", "stop")      # must be shut for anything to move
POLL = .05              # s
SETTLE = 3.             # s after ready: the boards report their switches
GATED = ("SDCARD_PRINT_FILE", "RESUME", "G28")
GRACE = 2.              # s a print's line may go on before PAUSE must have it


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
        self.actions = {n: self.default for n in self.labels}
        self.buttons = {}
        self.open = {n: False for n in self.labels}
        self.known = False      # the switches have been reported
        self.pausing = False    # PAUSE runs, or is on its way
        self.grace = 0.
        self.waiting = ''
        self.orig_check_move = None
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
        kin = self.printer.lookup_object('toolhead').get_kinematics()
        self.orig_check_move = kin.check_move
        kin.check_move = self._check_move

    def _ready(self):
        # (now every macro has its name)
        for cmd in GATED:
            base = self.gcode.register_command(cmd, None)
            if base is not None:
                self.gcode.register_command(
                    cmd, lambda gcmd, c=cmd, b=base: self._gated(c, b, gcmd),
                    desc=self.gcode.gcode_help.get(cmd))
        self.reactor.register_timer(self._poll,
                                    self.reactor.monotonic() + SETTLE)

    def _gated(self, cmd, base, gcmd):
        if self.blocking():
            if cmd == 'G28':
                self._hold()
            else:
                raise gcmd.error("%s: %s first (Settings, Safety & Alerts)" % (
                    "RESUME" if cmd == 'RESUME' else "Print not started",
                    self._close(self.blocking()).lower()))
        base(gcmd)

    # The switches
    def _poll(self, eventtime):
        now_open = {n: b.get_status(eventtime)['state'] != self.shut[n]
                    for n, b in self.buttons.items()}
        opened = [n for n in self.labels
                  if self.known and now_open[n] and not self.open[n]]
        closed = [n for n in self.labels
                  if self.known and self.open[n] and not now_open[n]]
        self.open, self.known = now_open, True
        for name in opened:
            self._opened(name, eventtime)
        for name in closed:
            if self.actions[name] != 'none':
                self.reactor.register_callback(
                    lambda e, t="%s closed" % (self.labels[name],):
                    self.gcode.respond_info(t))
        return eventtime + POLL

    def _opened(self, name, eventtime):
        action, label = self.actions[name], self.labels[name]
        if action == 'none':
            return
        logging.info("kiln_doors: %s opened (%s)", label, action)
        if (action == 'stop' and not self._hands_in()
                and self._active(eventtime)):
            self.printer.invoke_shutdown(
                "%s opened: the printer was stopped, as set for it (Settings,"
                " Safety & Alerts). FIRMWARE_RESTART once it is shut" % (label,))
            return
        if action in MOTION and self._print_state() == 'printing':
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

    def _pause(self, park):
        if self.pausing:
            return
        self.pausing = True
        self.grace = self.reactor.monotonic() + GRACE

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

    # What is going on
    def _print_state(self):
        stats = self.printer.lookup_object('print_stats', None)
        return stats.get_status(self.reactor.monotonic())['state'] \
            if stats is not None else ''

    def _setup(self):
        setup = self.printer.lookup_object('kiln_setup', None)
        return setup, getattr(setup, 'state', '')

    def _hands_in(self):
        """A guided run asks for something done by hand right now"""
        return self._setup()[1] == 'waiting_user'

    def _active(self, eventtime):
        heaters = self.printer.lookup_object('heaters')
        for name in heaters.get_status(eventtime)['available_heaters']:
            if heaters.lookup_heater(name).get_temp(eventtime)[1] > 0.:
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
        if any(move.axes_d[:3]) and self.blocking():
            self._hold()
        self.orig_check_move(move)

    def _may_go_on(self):
        """PAUSE's own park, and the end of the file's line before it"""
        pr = self.printer.lookup_object('pause_resume', None)
        return self.pausing and (self.reactor.monotonic() < self.grace
                                 or (pr is not None and pr.is_paused))

    def _hold(self):
        setup, state = self._setup()
        guided = state in ('running', 'waiting_user')
        if self._may_go_on():
            return
        if not guided and self._print_state() != 'printing':
            raise self.printer.command_error(
                "%s first: nothing moves while it is open (Settings,"
                " Safety & Alerts)" % (self._close(self.blocking()),))
        names = self.blocking()
        self.waiting = self._close(names)
        self.gcode.respond_raw("// action:notify %s to go on"
                               % (self.waiting,))
        logging.info("kiln_doors: waiting: %s", self.waiting)
        start = self.printer.lookup_object('kiln_print_start', None)
        watch = getattr(start, 'cancel_watch', None)
        try:
            while self.blocking() and not self._may_go_on():
                if self.printer.is_shutdown():
                    raise self.printer.command_error("Klipper shut down")
                if getattr(setup, 'abort_requested', False) is True:
                    raise self.printer.command_error("Aborted")
                if getattr(watch, 'active', False) is True:
                    raise self.printer.command_error("Print cancelled")
                self.reactor.pause(self.reactor.monotonic() + .1)
        finally:
            self.waiting = ''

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
