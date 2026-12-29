# Stock Klipper on the Sovol M1D (a proposal, simulator only)

**Don't flash this on a printer.** There is no Kiln OS for the M1D: no image,
no installer and no tool that flashes its boards. This is the board firmware
and a first config, to look at and to run in the simulator. Putting Sovol's
firmware back on a board hasn't been tested yet.

## What is here

| File | What |
|---|---|
| `tools/build_m1d_mcu.sh` | builds the boards' firmware from the same stock Klipper as Kiln OS's images (`buildroot/package/klipper`), without patches |
| `klipper/mcu-configs/sovolm1d-*.mainline.config` | the three builds: `usbcan`, `mainboard`, and `canboard` for the five others (built for the STM32F103) |
| `klipper/sovolm1d/printer.cfg` | T0 only, the nozzle changer's carriage homed and parked: homing with the eddy probe, gantry leveling, bed mesh, bed and T0 heating, printing |
| [hardware.md](hardware.md) | the boards, and where each fact comes from |

## Why stock Klipper

Sovol's Klipper (published at
[kilnos-labs/klipper-sovol-m1d](https://github.com/kilnos-labs/klipper-sovol-m1d))
changes how its boards react to faults. Read from its source, by us and by
DIEHARDave:

| | Stock Klipper | Sovol's |
|---|---|---|
| A timer scheduled too late ("Timer too close") | the board shuts down | logged, the board goes on |
| The move queue is full | the board shuts down (up to 1024 moves, as RAM allows) | the move is dropped (up to 65536, as RAM allows) |
| An output's next update doesn't come in time | the board shuts down | logged |
| I2C errors on the STM32F103 boards (the bed probe) | the board shuts down | the board resets the I2C bus and goes on, the host logs it |
| Heaters' `min_temp` and `max_temp` | checked by the board | set to -273.15 and 99999 at start ([DIEHARDave's fix](https://github.com/DIEHARDave/sovol-m1d-heater-limits)) |
| Boards homing together lose contact | stop after 25 ms (50 ms on Kiln OS) | after 500 ms |

The first row happens on a real printer: on DIEHARDave's, the host paused for
0.18 to 0.50 s, steps were made late, and parts printed with T1 to T6 came
out not square. Nothing stopped the print.

## Try it in the simulator

With [kiln-sim](https://github.com/kilnos-labs/kiln-sim) (its README, "Your
own firmware on its emulated boards"), which runs the firmware files on
seven emulated boards.

What ran there on 2026-12-29, with these files (the board ids swapped for
the emulated boards') and Kiln's Klipper patches on the host: homing with
the eddy probe, gantry leveling, a bed mesh, the bed and T0 heating (T0 to
200 °C), five small squares, `PROBE_ACCURACY`, a firmware restart and homing
again. A move out of range was refused. Not run: a whole sliced print, and
anything with T1 to T6.

Run again the same day with the corrections from DIEHARDave's printer: the
`canboard` build at 0x08008000, and the nozzle changer's carriage homed and
parked. Homing (also after the motors were off), gantry leveling, the bed
mesh, T0 to 200 °C and a little extrusion worked. `G28` never brought the two
carriages closer than they stood, also when the changer's began 60 mm from
T0, and a move of T0 to within 65 mm of the parked one was refused. The simulator
still starts these boards at 0x08002000, so the test put a small jump to
0x08008000 there.

The emulated boards are STM32s and start without a boot loader. The
simulator can't show how the real chips differ, how flashing works, or
electrical problems.

## What is missing

- the nozzle changer, on Kiln's shared tool change code (PR #125); T1 to T6
  share one extruder motor, and the docks' switches and the lock's switch
  say which nozzle is on
- the feeder
- the chamber heater's and the feeder's board can be missing, which stock
  Klipper doesn't allow for
- the device itself (`buildroot/board/sovolm1d`): the system image, its
  boot, install, updates and the way back

## Before anything goes on a real printer

1. A tested way to put a board's own firmware back, also on a board that no
   longer starts. The boot loader is known (CanBoot, on the six boards read),
   and a copy of each board's flash can be made ([hardware.md](hardware.md)),
   but nobody has flashed one either way yet.
2. The chips' markings: Sovol's source has workarounds for GD32 chips.
3. The USB-to-CAN board last: all the others are reached through it.
