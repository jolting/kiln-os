#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""HelixScreen asks for what exists in a printer's description.

One HelixScreen serves every printer: its pages ask helix::kiln::has(feature),
param(feature, name) and device_id() (kiln_device.h, /etc/kiln/device.json). A
name with a typo reads as "not there" and hides a page without a word, so the
names in the patches are checked here against klipper/common/features.toml,
the printers against buildroot/board/<printer>/device.toml, and the build
against a switch per printer coming back.
"""
import os
import re
import sys
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCHES = os.path.join(REPO, "buildroot/patches/shared/helixscreen")
HAS = re.compile(r'kiln::has\(\s*"([^"]+)"|(?<![\w.:>])has\(\s*"([a-z_]+\.[a-z_]+)"')
PARAM = re.compile(r'(?:kiln::|(?<![\w.:>]))param\(\s*"([a-z_]+\.[a-z_]+)"\s*,\s*"([^"]+)"')
DEVICE = re.compile(r'device_id\(\)\s*[!=]=\s*"([^"]+)"')
SWITCH = re.compile(r"HELIX_KILN_(AD5X|CREATOR5)\b")


def source():
    """{file: its lines the patches add and no later patch takes out}"""
    out = {}
    for name in sorted(os.listdir(PATCHES)):
        path = None
        with open(os.path.join(PATCHES, name), encoding="utf-8") as f:
            for line in f:
                if line.startswith("+++ "):
                    path = line[4:].split("\t")[0].strip()[2:]
                elif line.startswith("--- ") or path is None:
                    continue
                elif line.startswith("+"):
                    out.setdefault(path, []).append(line[1:].rstrip("\n"))
                elif line.startswith("-"):
                    lines = out.get(path, [])
                    if line[1:].rstrip("\n") in lines:
                        lines.remove(line[1:].rstrip("\n"))
    return {p: ls for p, ls in out.items()
            if p.startswith(("src/", "include/"))}


def main():
    with open(os.path.join(REPO, "klipper/common/features.toml"), "rb") as f:
        features = tomllib.load(f)
    devices = [d for d in os.listdir(os.path.join(REPO, "buildroot/board"))
               if os.path.exists(os.path.join(REPO, "buildroot/board", d,
                                              "device.toml"))]
    bad, asked = [], 0
    for path, lines in source().items():
        text = "\n".join(lines)
        for m in HAS.finditer(text):
            asked += 1
            name = m.group(1) or m.group(2)
            if name not in features:
                bad.append("%s: no feature %s" % (path, name))
        for m in PARAM.finditer(text):
            asked += 1
            if m.group(2) not in features.get(m.group(1), {}).get("params", {}):
                bad.append("%s: no parameter %s of %s"
                           % (path, m.group(2), m.group(1)))
        for m in DEVICE.finditer(text):
            asked += 1
            if m.group(1) not in devices:
                bad.append("%s: no printer %s" % (path, m.group(1)))
        for m in SWITCH.finditer(text):
            bad.append("%s: %s, a program for one printer" % (path, m.group(0)))
    if not asked:
        bad.append("nothing asked: did the names move?")
    for b in bad:
        print("test_screen_features: " + b)
    if not bad:
        print("test_screen_features: OK (%d questions)" % asked)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
