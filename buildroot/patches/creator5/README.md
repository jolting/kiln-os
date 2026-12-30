# Creator 5 / 5 Pro patches

Patches written for the Flashforge Creator 5 and Creator 5 Pro, after
`../shared/` (see `../README.md`). Only their images get them, but for
HelixScreen's: its program is the same for every printer, so every image has
them.

`helixscreen/`: the setup wizard waits for the printer instead of showing the
Connection step (0119), Boot into recovery and Return to Flashforge show only
where kiln_os lists them (0120), and the screen on Kiln's Creator 5 config
([../../../docs/creator5/screen.md](../../../docs/creator5/screen.md)): the
printer type follows `kiln-model` (0122), a home layout with all four
hotends (0123), Kiln's tool change (`creator5_toolchange`) as a tool
changer of its own (0124), the presets name Kiln's Klipper objects (0127,
written as 0121 before 1.3 took that number) and Purge Location (0128,
written as 0125).

`klipper/`: `probe_eddy_current` takes a sensor from another module (0011), for the
level board's probe (`klipper/creator5/extras/creator5_eddy.py`,
[../../../docs/creator5/board-firmware.md](../../../docs/creator5/board-firmware.md)
section 6).
