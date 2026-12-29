# Sovol M1D hardware

Only what the port relies on. Nothing here was measured by us. Sources:

- **S**: Sovol's Klipper source, `kilnos-labs/klipper-sovol-m1d`
- **D**: DIEHARDave's work on their own M1D, published in kiln-sim
  (`py/m1d/config/`, `qemu/hw/arm/kiln_m1d.c`)

## Boards

Seven boards run Klipper on one CAN bus, 1 Mbit/s, on PB8/PB9 of each.

| Board | Chip, as Sovol builds for it (D) | Application starts at (D) | Firmware here |
|---|---|---|---|
| USB-to-CAN, Y endstop, light | STM32F407, USB on PA11/PA12 | 0x08008000 | `usbcan` |
| Motion: X (2), Y (2), Z (4), bed | STM32F407 | 0x08008000 | `mainboard` |
| T0's toolhead: extruder, lift, eddy probe | STM32F103 | 0x08002000 | `canboard` |
| The changer's toolhead (T1-T6) | STM32F103 | 0x08002000 | `canboard` |
| The six nozzles' heaters, fans, dock switches | STM32F103 | 0x08002000 | `canboard` |
| The feeder (can be missing) | STM32F103 | 0x08002000 | `canboard` |
| The chamber heater (can be missing) | STM32F103 | 0x08002000 | `canboard` |

The chips may be GD32s: Sovol's source turns on a `CONFIG_USE_GD32F4` switch
in its USB code and names the GD32F303 in its PWM code (S). Not checked on a
board. Stock Klipper has none of those workarounds.

The application addresses are Klipper's defaults for these chips and what
Sovol's source is built with in the simulator. They haven't been compared
with a file read from a board.

## Ids on the CAN bus

Sovol's firmware has a fixed id for each board in its source
(`src/stm32/chipid.c`), so every M1D has the same ones (S). Stock Klipper
makes the id from the chip, so each printer has its own.

## Motors

13, each on a TMC2209 with its UART (D): two X carriages, two Y, four Z, T0's
lift and extruder, the changer's extruder, the feeder's selector and feed
motor. Stock Klipper drives them without changes.

## The bed probe

An LDC1612 eddy current sensor on T0's toolhead, I2C2, 12 MHz clock (S, D).
Its calibration goes up to 5.87 MHz, so stock Klipper needs
`max_sensor_hz: 6000000`. The calibration in `printer.cfg` is the
simulator's: a real printer needs its own.
