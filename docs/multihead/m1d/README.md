# The Sovol M1D on stock Klipper (kiln-sim only)

Never run on an M1D. DIEHARDave's hardware facts and boards for QEMU are what makes this possible
(kiln-sim, issue #17).

| File | What |
|---|---|
| `m1d_toolchange.py` | The M1D's moves for the shared change code ([../README.md](../README.md)) |
| `m1d.cfg` | T1 to T6, added to a T0 config: the second carriage, the changer's motor, the docks and the guard around them, the macros |
| `m1d_sovol_boards.py` | Stock Klipper on the host with **Sovol's firmware left on the boards** |

## Host only: nothing flashed

There is no known way yet to put Sovol's firmware back on a board, so the first step on a printer
can only be the host's software. Sovol's boards take every command stock Klipper v0.14 sends for this
config but one: the eddy probe's stop at a height. `m1d_sovol_boards.py` translates it.

Run on 2026-12-29 on the emulated boards, with firmware built from Sovol's published source and the
boards' own ids:

| | |
|---|---|
| Homing, gantry leveling, bed mesh, `PROBE_ACCURACY` | works |
| The probe against stock firmware on the boards | within 0.003 mm at 81 mesh points |
| T0, T1, T2, T5; a print with three heads | works |
| A nozzle that goes missing in a print, `RESUME` | works |
| `FIRMWARE_RESTART`, homing after it | works |
| A move into the docks, or `G28 X` with Y not homed | refused, nothing moves |
| `METHOD=tap` probing | refused: the board can't |

What the host alone puts right: the temperature limits. With the bed's `min_temp` above the room's
temperature, Sovol's host starts and goes on, stock Klipper on the same boards stops the printer.

What it can't put right, because it is in the boards' firmware: a timer that is too late, a full move
queue, a missed output and I2C errors don't stop a board.

Not tried: the feeder, the chamber heater, the probe's temperature compensation, and the firmware
files that are on printers (Sovol's updates don't have them; these were built from the source).
The printer's touch screen and web interface expect Sovol's Klipper.
