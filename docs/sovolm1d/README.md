# Stock Klipper on the Sovol M1D (a proposal, simulator only)

**Don't flash this on a printer.** There is no Kiln OS for the M1D: no image,
no installer and no tool that flashes its boards. This is the board firmware
and a first config, to look at and to run in the simulator. How to put
Sovol's firmware back on a board isn't known yet.

## What is here

| File | What |
|---|---|
| `tools/build_m1d_mcu.sh` | builds the boards' firmware from the same stock Klipper as Kiln OS's images (`buildroot/package/klipper`), without patches |
| `klipper/mcu-configs/sovolm1d-*.mainline.config` | the three builds: `usbcan`, `mainboard`, and `canboard` for the five STM32F103 boards |
| `klipper/sovolm1d/printer.cfg` | T0 only: homing with the eddy probe, gantry leveling, bed mesh, bed and T0 heating, printing |
| [hardware.md](hardware.md) | the boards, and where each fact comes from |

## Why stock Klipper

Sovol's Klipper (published at
[kilnos-labs/klipper-sovol-m1d](https://github.com/kilnos-labs/klipper-sovol-m1d))
changes how its boards react to faults. Read from its source:

| | Stock Klipper | Sovol's |
|---|---|---|
| A timer scheduled too late ("Timer too close") | the board shuts down | logged, the board goes on |
| The move queue is full | the board shuts down | the move is dropped |
| An output's next update doesn't come in time | the board shuts down | logged |
| I2C errors on the STM32F103 boards (the bed probe) | the board shuts down | ignored |
| Heaters' `min_temp` and `max_temp` | checked by the board | set to -273.15 and 99999 at start ([DIEHARDave's fix](https://github.com/DIEHARDave/sovol-m1d-heater-limits)) |
| Boards homing together lose contact | stop after 25 ms (50 ms on Kiln OS) | after 500 ms |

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

1. Which boot loader is on each board, and how a file gets on it.
2. A copy of each board's own firmware, and a tested way to put it back,
   also on a board that no longer starts.
3. The chips' markings: Sovol's source has workarounds for GD32 chips.
