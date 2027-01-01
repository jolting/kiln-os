#!/usr/bin/env bash
# The rescue kit (tools/make_rescue_kit.sh): every file its README.txt names
# is in the zip. Made-up boot loader files; needs zip and python3.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
command -v zip >/dev/null || { echo "skipped: no zip"; exit 0; }
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
mkdir "$W/boot"
{ head -c $((0x7f0)) /dev/zero; printf KILNUSB2; head -c 64 /dev/zero; } > "$W/boot/spl-usb2.bin"
printf 'ums 0 mmc 0:0' > "$W/boot/u-boot-usb2.bin"
"$REPO/tools/make_rescue_kit.sh" -b "$W/boot" -V v0.0.0 -o "$W/kit.zip" > "$W/log" 2>&1 || { cat "$W/log"; exit 1; }
python3 - "$W/kit.zip" <<'PY'
import re, sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
names = set(z.namelist())
top = sorted(names)[0].split("/")[0]
text = z.read(top + "/README.txt").decode()
want = sorted(set(re.findall(r"(?:docs|tools|boot|u-boot)/[\w./-]*\.(?:md|py|bin)", text)))
bad = [w for w in want if "%s/%s" % (top, w) not in names]
for w in want:
    print("%s %s" % ("FAIL" if w in bad else "ok  ", w))
assert len(want) >= 5, want
print("%d missing" % len(bad) if bad else "all passed")
sys.exit(bool(bad))
PY
