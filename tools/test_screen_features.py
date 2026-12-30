#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""HelixScreen asks for what exists in a printer's description.

One HelixScreen serves every printer: its pages ask helix::kiln::has(feature),
param(feature, name) and device_id() (kiln_device.h, /etc/kiln/device.json). A
name with a typo reads as "not there" and hides a page without a word, so the
names in the patches are checked here against klipper/common/features.toml,
the printers against buildroot/board/<printer>/device.toml, and the build
against a switch per printer coming back.

kKnownPrinters (kiln_device.cpp) is what the screen goes by when a printer's
device.json is missing or broken. It is checked against the device.toml too:
every printer with a HelixScreen is in it, with every name the patches ask for.
"""
import json
import os
import re
import subprocess
import sys
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCHES = os.path.join(REPO, "buildroot/patches")
# The order helixscreen.mk applies them in
FOLDERS = ("shared", "ad5x", "creator5")
DEVICE_PY = os.path.join(REPO, "buildroot/board/common/kiln_device.py")
HAS = re.compile(r'kiln::has\(\s*"([^"]+)"|(?<![\w.:>])has\(\s*"([a-z_]+\.[a-z_]+)"')
PARAM = re.compile(r'(?:kiln::|(?<![\w.:>]))param\(\s*"([a-z_]+\.[a-z_]+)"\s*,\s*"([^"]+)"')
DEVICE = re.compile(r'device_id\(\)\s*[!=]=\s*"([^"]+)"')
KNOWN = re.compile(r'\{"(\w+)",\s*R"\((.*?)\)"\}', re.S)
SWITCH = re.compile(r"HELIX_KILN_(AD5X|CREATOR5)\b")


def source():
    """{file: its lines the patches add and no later patch takes out}"""
    out = {}
    for patch in (os.path.join(PATCHES, folder, "helixscreen", name)
                  for folder in FOLDERS for name in sorted(os.listdir(
                      os.path.join(PATCHES, folder, "helixscreen")))
                  if name.endswith(".patch")):
        path = None
        with open(patch, encoding="utf-8") as f:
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


def known_printers(text, asked):
    """What is wrong in kKnownPrinters, @p asked = {(feature, parameter or None)}"""
    known = {c: json.loads(j) for c, j in KNOWN.findall(text)}
    bad = []
    for name in os.listdir(os.path.join(REPO, "buildroot/board")):
        toml = os.path.join(REPO, "buildroot/board", name, "device.toml")
        config = os.path.join(REPO, "buildroot/configs", name + "_defconfig")
        if not os.path.exists(toml) or not os.path.exists(config):
            continue
        with open(config, encoding="utf-8") as f:
            if "BR2_PACKAGE_HELIXSCREEN=y\n" not in f.read():
                continue
        # What the image gets as /etc/kiln/device.json
        want = json.loads(subprocess.check_output(
            [sys.executable, DEVICE_PY, "json", toml]))
        code = want["codename"]
        # kiln-model's name for a Pro has the same description
        for c in [code] + [k for k in known if k == code + "Pro"]:
            have = known.get(c)
            if have is None:
                bad.append("kKnownPrinters: no %s" % c)
                continue
            if have.get("id") != name:
                bad.append("kKnownPrinters: %s is not %s" % (c, name))
            for feature, param in sorted(asked, key=str):
                if param is None:
                    a = have.get("features", {}).get(feature)
                    b = want["features"].get(feature)
                else:
                    a = have.get("feature_params", {}).get(feature, {}).get(param)
                    b = want.get("feature_params", {}).get(feature, {}).get(param)
                if a != b:
                    bad.append("kKnownPrinters: %s has %s %s = %r, its device.toml %r"
                               % (c, feature, param or "", a, b))
    return bad


def main():
    with open(os.path.join(REPO, "klipper/common/features.toml"), "rb") as f:
        features = tomllib.load(f)
    devices = [d for d in os.listdir(os.path.join(REPO, "buildroot/board"))
               if os.path.exists(os.path.join(REPO, "buildroot/board", d,
                                              "device.toml"))]
    bad, asked, names, known = [], 0, set(), ""
    for path, lines in source().items():
        text = "\n".join(lines)
        if path == "src/platform/kiln_device.cpp":
            known = text
        for m in HAS.finditer(text):
            asked += 1
            name = m.group(1) or m.group(2)
            names.add((name, None))
            if name not in features:
                bad.append("%s: no feature %s" % (path, name))
        for m in PARAM.finditer(text):
            asked += 1
            names.add((m.group(1), m.group(2)))
            if m.group(2) not in features.get(m.group(1), {}).get("params", {}):
                bad.append("%s: no parameter %s of %s"
                           % (path, m.group(2), m.group(1)))
        for m in DEVICE.finditer(text):
            asked += 1
            if m.group(1) not in devices:
                bad.append("%s: no printer %s" % (path, m.group(1)))
        for m in SWITCH.finditer(text):
            bad.append("%s: %s, a program for one printer" % (path, m.group(0)))
    bad += known_printers(known, names)
    if not asked:
        bad.append("nothing asked: did the names move?")
    for b in bad:
        print("test_screen_features: " + b)
    if not bad:
        print("test_screen_features: OK (%d questions)" % asked)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
