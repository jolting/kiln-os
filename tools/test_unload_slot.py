#!/usr/bin/env python3
"""UNLOAD_FILAMENT SLOT= (klipper/ad5x/macros/quick_actions.cfg) takes the
slots the IFS has: 4, or more behind a splitter board (printer.ifs
channel_count), and refuses the rest. Renders the macro, needs jinja2."""
import configparser
import os
import sys

import jinja2

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(REPO, "klipper/ad5x/macros/quick_actions.cfg")


class Refused(Exception):
    pass


def refuse(msg):
    raise Refused(msg)


def render(slot, ifs):
    c = configparser.RawConfigParser(strict=False, comment_prefixes=("#",),
                                     inline_comment_prefixes=None)
    c.read(CFG)
    env = jinja2.Environment("{%", "%}", "{", "}",
                             extensions=["jinja2.ext.do"])
    printer = {"print_stats": {"state": "standby"}}
    if ifs is not None:
        printer["ifs"] = dict({"channel": 0, "active_channel": 0,
                               "loaded_channels": []}, **ifs)
    try:
        out = env.from_string(c["gcode_macro UNLOAD_FILAMENT"]["gcode"]).render(
            printer=printer, params={"SLOT": slot}, action_raise_error=refuse)
    except Refused as e:
        return "refused: %s" % e
    return " ".join(out.split())


CASES = [
    # SLOT, printer.ifs, what comes out starts with
    ("1", {"channel_count": 4}, "IFS_UNLOAD SLOT=1 "),
    ("4", {"channel_count": 4}, "IFS_UNLOAD SLOT=4 "),
    ("5", {"channel_count": 4},
     "refused: UNLOAD_FILAMENT: SLOT=5 is not a slot (1 to 4)"),
    ("5", {"channel_count": 8}, "IFS_UNLOAD SLOT=5 "),
    ("16", {"channel_count": 16}, "IFS_UNLOAD SLOT=16 "),
    ("9", {"channel_count": 8},
     "refused: UNLOAD_FILAMENT: SLOT=9 is not a slot (1 to 8)"),
    ("0", {"channel_count": 8}, "refused: UNLOAD_FILAMENT: SLOT=0 "),
    ("x", {"channel_count": 8}, "refused: UNLOAD_FILAMENT: SLOT=x "),
    ("2.5", {"channel_count": 8}, "refused: UNLOAD_FILAMENT: SLOT=2.5 "),
    # a module without the field: 4
    ("4", {}, "IFS_UNLOAD SLOT=4 "),
    ("5", {}, "refused: UNLOAD_FILAMENT: SLOT=5 is not a slot (1 to 4)"),
    ("1", None, "refused: UNLOAD_FILAMENT: SLOT= needs Kiln's IFS module"),
]
bad = 0
for slot, ifs, want in CASES:
    got = render(slot, ifs)
    ok = got.startswith(want)
    bad += not ok
    print("%s SLOT=%s ifs=%s: %s" % ("ok  " if ok else "FAIL", slot, ifs, got))
print("%d failed" % bad if bad else "all passed")
sys.exit(bool(bad))
