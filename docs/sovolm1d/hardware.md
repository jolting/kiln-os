# Sovol M1D hardware

Only what the port relies on. We have no M1D: nothing here was measured by us.
Sources:

- **S**: Sovol's Klipper source, `kilnos-labs/klipper-sovol-m1d`
- **D**: DIEHARDave's work on their own M1D, published in kiln-sim
  (`py/m1d/config/`, `qemu/hw/arm/kiln_m1d.c`)
- **P**: DIEHARDave's printer (Sovol's firmware 184): its config and
  `klippy.log`, and its six boards read with Klipper's `debug_read`, without
  flashing anything
  ([kiln-sim issue #17](https://github.com/kilnos-labs/kiln-sim/issues/17#issuecomment-8198245549)).
  It has no chamber heater, so that board is known from Sovol's config only.

Every pin, motor direction, rotation distance, sense resistor and driver
address in `klipper/sovolm1d/printer.cfg` that was there on 2026-12-29
matches that printer (P).

## Boards

Seven boards run Klipper on one CAN bus, 1 Mbit/s, on PB8/PB9 of each (S, P).

| Board | Chip, as Sovol builds for it (D, P) | Flash (P) | Firmware here |
|---|---|---|---|
| USB-to-CAN, Y endstop, light | STM32F407, USB on PA11/PA12 | 512 KiB | `usbcan` |
| Motion: X (2), Y (2), Z (4), bed | STM32F407 | 1024 KiB | `mainboard` |
| T0's toolhead: extruder, lift, eddy probe | STM32F103 | 128 KiB | `canboard` |
| The changer's toolhead (T1-T6) | STM32F103 | 128 KiB | `canboard` |
| The six nozzles' heaters, fans, dock switches | STM32F103 | 512 KiB | `canboard` |
| The feeder (can be missing) | STM32F103 | 128 KiB | `canboard` |
| The chamber heater (can be missing) | STM32F103 | not read | `canboard` |

### Boot loader

Each of the six boards read has CanBoot (now called Katapult) in the first
32 KiB, and its Klipper starts at **0x08008000** (P). The USB-to-CAN board's
CanBoot is reached over USB, the others' over CAN. The chamber heater's board
is assumed to be the same. Read protection is off on all six, so a copy of
each board's whole flash can be made. Flashing through CanBoot, and putting
Sovol's firmware back that way, is untested.

### The real chips

- The four "STM32F103" boards read have a Cortex-M4 (r0p1). An STM32F103 has a
  Cortex-M3, a GD32F303 has an M4, and Sovol's PWM code names the GD32F303
  (S, P).
- The two "STM32F407" boards give the F407's device id (0x413), with a
  revision that no ST chip known to us has (0x22020413). They may be GD32s
  too: Sovol's source turns on a `CONFIG_USE_GD32F4` switch in its USB code
  (S, P).

Only the markings on the chips will tell. Stock Klipper has none of Sovol's
workarounds for them. The one that matters first is in the USB code
(`usbotg.c`: VBUS sensing, the receive endpoints enabled again, a FIFO
flushed): without it the USB-to-CAN board may not come up on USB, and every
other board is reached through it. So that board would be flashed last.

## Ids on the CAN bus

Sovol's firmware has a fixed id for each board in its source
(`src/stm32/chipid.c`), so every M1D has the same ones (S). Stock Klipper
makes the id from the chip, so each printer has its own. The boot loaders of
the four "STM32F103" boards have Sovol's fixed ids too (P).

## Motors

13, each on a TMC2209 with its UART (D): two X carriages, two Y, four Z, T0's
lift and extruder, the changer's extruder, the feeder's selector and feed
motor. Stock Klipper drives them without changes.

T0's lift: 0.65 A, held with 0.35 A, is from Sovol's firmware 186. Firmware
184 has 0.5 A and 0.3 A (P).

The two X carriages share one rail. The nozzle changer's parks at X 368.4, T0
goes to X 304, and Sovol keeps at least 65 mm between them (S, P). With its
motor off the changer's carriage can be anywhere, so it has to be homed and
parked even where only T0 prints.

## The bed probe

An LDC1612 eddy current sensor on T0's toolhead, I2C2, 12 MHz clock (S, D).
Its calibration goes up to 5.87 MHz, so stock Klipper needs
`max_sensor_hz: 6000000`. The calibration in `printer.cfg` is the
simulator's: a real printer needs its own. The coil's temperature sensor is
on PA3 of T0's toolhead, the same kind of thermistor as T0's (P).
