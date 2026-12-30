# Checklist: a printer with several heads

What every such printer must do, whatever its hardware, and how each one does it. Add a column for
yours. Everything is checked in the simulator first, then on the printer, in this order.

The *how* is in the printer's description (`device.toml`, `"tool.multi"`,
[features.toml](../../klipper/common/features.toml)), so that the shared code, the tests and the
screen can ask for it. The *what* is the same for all: kiln-sim runs one set of tests on every printer
(`npm run test:heads`) and picks the ones for its way of doing things.

## How each printer does it

| | In the description | Creator 5 | Sovol M1D | Snapmaker U1 |
|---|---|---|---|---|
| Heads | `count`, `kind` | 4 `docked_head` | 7 `nozzle_swap`, T0 fixed | 4 `docked_head` |
| Nozzles' X/Y | `xy_alignment` | `alignment_bowl` | `camera` | `head_coil` |
| Nozzles' height | `nozzle_height` | `alignment_bowl` | `nozzle_switch` | `head_coil` |
| Z homes with | - | a pin on the carriage | T0's eddy probe | T0 |
| Part fans | `part_fan` | `shared` | `per_carriage` | not written down yet |
| Cuts the hotends' supply | `hotend_power_switch` | yes | none known | not written down yet |

- **`alignment_bowl`**: each nozzle touches a round bowl under the build plate, down for its height and
  sideways for X/Y ([kiln_multihead_align](../../klipper/common/extras/kiln_multihead_align.py)).
- **`camera`**: a camera behind the bed looks up at each nozzle's tip, the head moves until it is
  centered. Kiln has nothing for this yet. The programs that find the nozzle in Sovol's pictures
  aren't in its published source.
- **`nozzle_switch`**: each nozzle presses one fixed switch, T0 first, the difference to T0's is its
  height ([kiln_nozzle_switch](../../klipper/common/extras/kiln_nozzle_switch.py)).
- **`head_coil`**: each head has a coil of its own, whose frequency says how near metal is, and
  measures its own X, Y and Z with it (Snapmaker's `XYZ_OFFSET_CALIBRATE`). Kiln has nothing for
  this yet.

A small test print can check X/Y on any of them; the Creator 5 has one (`KILN_ALIGN_CYLINDERS`).

## 1. No nozzle hits the bed

**The most important one.** Z is homed with one reference on the carriage: a pin, a coil, or one
head's nozzle. Every other nozzle hangs higher or lower than that. Its *height* is the Z where it
meets the bed. If that is wrong by 0.3 mm, the first layer is printed into the bed.

| | Test in kiln-sim | Creator 5 | M1D |
|---|---|---|---|
| Every head at Z 0.3 is 0.3 mm over the bed, all over it, and where the file says in X/Y | `nozzle-over-bed` | simulator | simulator |
| A move below the bed is refused, with every head | `nozzle-over-bed` | simulator | simulator |
| A head whose height was never measured doesn't get near the bed | `unknown-height` | simulator | simulator |
| Homing Z with another head on is refused, or still right | `home-with-a-head-on` | simulator | simulator |
| The heights are measured right, the printer's own way | `nozzle-height` | simulator | simulator |
| The bed mesh has the plate's shape | `mesh` | simulator | simulator |

Open on the Creator 5: Z 0 is where the pin *triggers*, a little after it touches the bed, and nothing
corrects for that. In kiln-sim the pin has to be pushed 0.05 mm, so every nozzle ends up 0.055 mm too
low there. On the printer the one comparison we have, a paper test with T3 (2026-12-12), also said
0.055 mm more than the bowl, but paper has a thickness too. Measure it on the printer.

On the M1D a `G28 Z` with one of T1 to T6 at work is refused by the floor, in the middle of homing. It
should pick T0 first, or refuse before anything moves.

The floor can only be as right as the heights: it doesn't notice a wrong one. So on the printer,
before the first print with a head:

- [ ] Clean nozzles, the plate on, nothing on it.
- [ ] With a switch or a bowl: every nozzle's tip wiped hot, T0's above all. A strand under T0 makes
      every other head too low by as much.
- [ ] Home, then the reference first: the head it belongs to (or T0) by the paper test. A wrong
      reference is wrong for every head.
- [ ] Every head by the paper test, starting well above the bed, one after the other.
- [ ] `KILN_Z_OFFSET` or `[save_variables]` shows a height for every head, none missing, none far from
      the others.
- [ ] The first layer of each head alone, watched, a hand on the power switch.
- [ ] Again after a nozzle was changed, after a probe was calibrated, and after a head was off.

## 2. Heads and docks

| | Test | Creator 5 | M1D |
|---|---|---|---|
| Every head is picked up and put back; the switches agree | `change` | simulator, printer (before the code was shared) | simulator |
| No other move goes into the docks, and homing doesn't run along them | `docks` | simulator | simulator |
| Two carriages keep their distance, also from an unknown start | by hand | - | simulator |

On the printer: heaters off, `dry_run: True` first, then each head at low speed, one at a time.

## 3. Heat

| | Test | Creator 5 | M1D |
|---|---|---|---|
| A heater that doesn't heat stops the printer | `heater-dead`, `bed-dead` | simulator | simulator |
| A sensor's broken wire, or a sensor out of its block, stops it | `sensor-open`, `sensor-loose` | simulator | simulator |
| A heater whose switch is stuck on: the printer stops and it cools | `heater-stuck` | simulator | **gap**: it stops, the nozzle goes on heating |
| `M112` stops everything, a restart brings it back | `emergency-stop` | simulator | simulator |

## 4. Printing

| | Test | Creator 5 | M1D |
|---|---|---|---|
| Homing and fast moves keep their place | `home` | simulator | simulator |
| A print with three heads: place, temperature and part fan after every change | `print` | simulator | simulator |
| Several prints in a row | `prints-in-a-row` | simulator | simulator |
| A change that fails pauses the print; `RESUME` goes on with it | `resume-*`, `cancel` | simulator | simulator |
| Paused, another head picked up by hand: never on with the wrong one | `pause-by-hand` | simulator | simulator |
| Each nozzle's X/Y, the printer's own way | `xy-alignment` | simulator | **gap** |

## 5. Not in the shared tests yet

- Filament: loading, runout, a clog. On the Creator 5 `mcu/test/faults.mjs`; the M1D's feeder isn't set
  up on stock Klipper.
- A shared `PRINT_START`: the M1D's config has none, so nothing sets which heads stay warm between
  their turns (the change itself knows it).
- The M1D's chamber heater, whose board can be missing.

*simulator* means kiln-sim, not a real printer. The shared code hasn't run on any real printer yet.
