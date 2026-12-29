# Stock Klipper on the host with Sovol's firmware still on the M1D's boards
# (nothing flashed). Run in kiln-sim only, NEVER ON AN M1D.
#
# Every board takes stock Klipper's commands but one: T0's toolhead, which
# has the eddy probe. Its firmware is of v0.13.0-407 and stops a move at a
# sensor value with ldc1612_setup_home (Klipper's then, with one argument
# more of Sovol's); Klipper v0.14 does it with trigger_analog. This says
# the one in the other's words. The rest of the probe is stock Klipper's.
#
#   [m1d_sovol_boards]       before [probe_eddy_current]
#
# Not translated: "tap" probing (METHOD=tap), which needs v0.14's filter on
# the board; it is refused.
#
# What Sovol's firmware does with a fault stays as it is: a timer too late, a
# full move queue, a missed output and I2C errors don't stop the board.
# Klipper's host can't change that.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import mcu
from . import trigger_analog

THRESHOLD_HOMING = 0        # Sovol's argument: 1 is its own touch probing


class NoFilter:
    """The board has no filter: only a plain comparison is asked of it"""
    def __init__(self, *args):
        pass

    def set_filter_design(self, design):
        pass

    def set_offset_scale(self, *args, **kw):
        pass


class SovolTrigger(trigger_analog.MCU_trigger_analog):
    REASON_SENSOR = mcu.MCU_trsync.REASON_COMMS_TIMEOUT + 1

    def _build_config(self):
        cq = self._dispatch.get_command_queue()
        self._setup_cmd = self._mcu.lookup_command(
            "ldc1612_setup_home oid=%c clock=%u threshold=%u trsync_oid=%c"
            " trigger_reason=%c error_reason=%c homing_method=%u", cq=cq)
        self._state_cmd = self._mcu.lookup_query_command(
            "query_ldc1612_home_state oid=%c",
            "ldc1612_home_state oid=%c homing=%c trigger_clock=%u",
            oid=self._sensor.oid, cq=cq)

    def _clear_home(self):
        self._setup_cmd.send([self._sensor.oid, 0, 0, 0, 0, 0, 0])
        params = self._state_cmd.send([self._sensor.oid])
        return self._mcu.clock_to_print_time(
            self._mcu.clock32_to_clock64(params['trigger_clock']))

    def home_start(self, print_time, sample_time, sample_count, rest_time,
                   triggered=True):
        value = int(self._trigger_value)
        if self._trigger_type != 'gt' or value <= 0:
            raise self._printer.command_error(
                "Sovol's board firmware can only probe without touching"
                " (not METHOD=tap)")
        self._last_trigger_time = 0.
        completion = self._dispatch.start(print_time)
        clock = self._mcu.print_time_to_clock(print_time)
        self._setup_cmd.send(
            [self._sensor.oid, clock, value, self._dispatch.get_oid(),
             mcu.MCU_trsync.REASON_ENDSTOP_HIT, self.REASON_SENSOR,
             THRESHOLD_HOMING], reqclock=clock)
        return completion

    def home_wait(self, home_end_time):
        self._dispatch.wait_end(home_end_time)
        res = self._dispatch.stop()
        when = self._clear_home()
        if res == mcu.MCU_trsync.REASON_COMMS_TIMEOUT:
            raise self._printer.command_error(
                "Communication timeout during homing")
        if res == self.REASON_SENSOR:
            raise self._printer.command_error("Eddy current sensor error")
        if res != mcu.MCU_trsync.REASON_ENDSTOP_HIT:
            return 0.
        self._last_trigger_time = when
        return when


class SovolBoards:
    def __init__(self, config):
        if config.get_printer().lookup_object('probe', None) is not None:
            raise config.error("[m1d_sovol_boards] goes before"
                               " [probe_eddy_current]")
        trigger_analog.MCU_trigger_analog = SovolTrigger
        trigger_analog.MCU_SosFilter = NoFilter


def load_config(config):
    return SovolBoards(config)
