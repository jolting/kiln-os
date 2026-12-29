#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build stock Klipper for the Sovol M1D's boards (docs/sovolm1d/README.md):
# the same Klipper version as the image's (buildroot/package/klipper), no
# patches. It only makes files. There is no tool here to flash them, and no
# tested way back to Sovol's firmware yet: don't put them on a printer.
#
# usage: tools/build_m1d_mcu.sh [klipper repository]
#   default: firmware/builds/klipper-mainline, cloned when missing
# Output: firmware/builds/sovolm1d/<version>/
#   usbcan.bin     the USB-to-CAN board (STM32F407)
#   mainboard.bin  the motion board (STM32F407)
#   canboard.bin   the five others (built for the STM32F103): T0's toolhead, the nozzle
#                  changer's, the nozzle heaters, the feeder, the chamber
#   *.dict, SHA256SUMS
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=arm_toolchain.sh
. "$REPO/tools/arm_toolchain.sh"
if ! arm_toolchain_setup; then
    echo "no arm-none-eabi-gcc (see tools/arm_toolchain.sh)" >&2; exit 1
fi
MK=$REPO/buildroot/package/klipper/klipper.mk
REV=$(sed -n 's/^KLIPPER_VERSION = //p' "$MK")
VERSION=$(sed -n 's/^KLIPPER_DESCRIBE = //p' "$MK")
[ -n "$REV" ] && [ -n "$VERSION" ] || { echo "no Klipper version in $MK" >&2; exit 1; }
KLIPPER=${1:-$REPO/firmware/builds/klipper-mainline}
[ -d "$KLIPPER" ] || git clone -q https://github.com/Klipper3d/klipper "$KLIPPER"
git -C "$KLIPPER" cat-file -e "$REV^{commit}" 2>/dev/null || git -C "$KLIPPER" fetch -q origin

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
mkdir "$WORK/k" "$WORK/new"
git -C "$KLIPPER" archive "$REV" | tar x -C "$WORK/k"
echo "$VERSION-kiln" > "$WORK/k/klippy/.version"

# The boot loader (CanBoot) keeps the first 32 KiB of the flash, on every
# board (read from a real M1D: docs/sovolm1d/hardware.md)
build() {       # BOARD APPLICATION_ADDRESS RAM_END
    local c=$WORK/$1.config out=$WORK/out-$1/ sp
    cp "$REPO/klipper/mcu-configs/sovolm1d-$1.mainline.config" "$c"
    { make -s -C "$WORK/k" KCONFIG_CONFIG="$c" OUT="$out" olddefconfig &&
        make -s -C "$WORK/k" -j"${KILN_JOBS:-$(nproc)}" KCONFIG_CONFIG="$c" OUT="$out"
    } > "$WORK/$1.log" 2>&1 || { tail -30 "$WORK/$1.log" >&2; exit 1; }
    grep -qx "CONFIG_FLASH_APPLICATION_ADDRESS=$2" "$c" \
        || { echo "$1: not linked for $2" >&2; exit 1; }
    sp=0x$(od -An -tx4 -N4 "$out/klipper.bin" | tr -d ' ')
    [ $((sp)) -gt $((0x20000000)) ] && [ $((sp)) -le $(($3)) ] \
        || { echo "$1: stack pointer $sp outside the RAM" >&2; exit 1; }
    cp "$out/klipper.bin" "$WORK/new/$1.bin"
    cp "$out/klipper.dict" "$WORK/new/$1.dict"
}
build usbcan 0x8008000 0x20020000
build mainboard 0x8008000 0x20020000
build canboard 0x8008000 0x20005000

DEST=$REPO/firmware/builds/sovolm1d/$VERSION
rm -rf "$DEST"
mkdir -p "$DEST"
cp "$WORK/new"/* "$DEST/"
(cd "$DEST" && sha256sum ./*.bin > SHA256SUMS)
echo "Built $VERSION in $DEST (for the simulator: don't flash them)"
