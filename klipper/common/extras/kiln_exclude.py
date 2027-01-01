# Kiln's own moves while the file is inside an excluded object
#
# [kiln_exclude]          # after [exclude_object]
#
# KILN_EXCLUDE HOLD=<who>      leave the excluded object (if the file is in
#                              one): moves count again
# KILN_EXCLUDE RELEASE=<who>   the last one who held it: back into it
# KILN_EXCLUDE END=1           leave it for good (the print is over)
#
# Klipper's exclude_object skips every G-code move between an excluded
# object's start and its end in the file, also those of a pause, a tool
# change or a cancel that falls in between: the head stayed where it was (at
# the purge spot, say), and the next object's first move crossed the docks.
# It also remembers, per extruder, how far the file ran ahead of the head,
# and adds that to the extruder's next move: after a tool change, whose dock
# moves it doesn't see, that was a move to purge spot + leftover. And it
# compares the extruders' E positions with each other as if there was one:
# leaving an object with another tool asked for hundreds of mm of filament.
# So whoever moves the head by itself holds first and releases last; a tool
# change also brings the E bookkeeping to its new extruder.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.


class KilnExclude:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.holders = set()
        self.name = None        # the object to go back into
        self.printer.register_event_handler("virtual_sdcard:reset_file",
                                            self._reset)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('KILN_EXCLUDE', self.cmd_KILN_EXCLUDE,
                               desc=self.cmd_KILN_EXCLUDE_help)

    def _reset(self):
        self.holders.clear()
        self.name = None

    cmd_KILN_EXCLUDE_help = ("Kiln's moves inside an excluded object:"
                             " HOLD=<who>, RELEASE=<who> or END=1")

    def cmd_KILN_EXCLUDE(self, gcmd):
        eo = self.printer.lookup_object('exclude_object', None)
        if eo is None:
            return
        hold, release = gcmd.get('HOLD', None), gcmd.get('RELEASE', None)
        if hold is not None:
            self.holders.add(hold)
            self._leave(eo)
        elif release is not None:
            self.holders.discard(release)
            self._level(eo)
            if not self.holders and self.name is not None:
                eo.current_object, self.name = self.name, None
        elif gcmd.get_int('END', 0):
            self._leave(eo)
            self._reset()

    def _leave(self, eo):
        if (eo.current_object is None
                or eo.current_object not in eo.excluded_objects):
            return
        self.name, eo.current_object = eo.current_object, None
        self._level(eo)

    def _level(self, eo):
        """What exclude_object carries over, settled: the next move goes
        where the G-code says, with the extruder in use"""
        if eo.next_transform is None:       # nothing excluded yet
            return
        for offset in eo.extrusion_offsets.values():
            offset[:3] = [0.] * len(offset[:3])
        eo.in_excluded_region = False
        eo.extruder_adj = 0
        pos = eo.get_position()
        eo.last_position_extruded[:] = pos
        eo.last_position_excluded[:] = pos
        eo.max_position_extruded = eo.max_position_excluded = pos[3]
        self.printer.lookup_object('gcode_move').reset_last_position()

    def get_status(self, eventtime):
        return {'held': bool(self.holders), 'object': self.name}


def load_config(config):
    return KilnExclude(config)
