#!/usr/bin/env python3
"""Every sentence Kiln's guided runs show is one the screen can translate

The Klipper side writes its questions in English (creator5_carriage.py,
creator5_ripple_calibrate.py, kiln_tool_offsets.py, print.cfg, setup.cfg); the
screen looks each one up in a table (kiln_run_text.cpp, HelixScreen patches
shared/helixscreen/2164 and later) with "{}" for its values. A question changed here and not there
would show in English on a Russian screen. Checks also that every sentence of
the table has a Russian text with as many values.

Copyright (C) 2026  Kiln OS contributors

This file may be distributed under the terms of the GNU GPLv3 license.
"""
import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
KLIPPER = ROOT / "klipper"
PATCHES = ROOT / "buildroot/patches"
VALUE = re.compile(r"%[-+ 0#]*\d*(?:\.\d+)?[sdfg]")
# The screen puts the unit to a temperature before it looks a sentence up
UNIT = re.compile(r"\{\} C\b")

# For the console, the log or a config error, or not a sentence at all
NOT_SHOWN = re.compile(
    r"^creator5_carriage: |^kiln_tool_offsets: |^filament_switch_sensor "
    r"|^T= is a toolhead|^TOOLS=|^Every tool must be in its dock"
    r"|^SET_IDLE_TIMEOUT|^SELECT_TOOL|^UNSELECT_TOOL|^[A-Z_]+_[A-Z_]+\b"
    r"|^G\d+|^M\d+|^gcode_macro |^_KILN")
# Step names (the wizard's list) and results only the console shows
CONSOLE = {
    "Nozzle heights (bowl)", "Nozzle X/Y", "Change filament", "Tool offsets", "Tool docks: {}",
    "Nozzle heights: {}", "Nozzle X/Y: {}", "Carriage: {}",
    "Tool offsets: {}", "Heaters: saved and in use", "Heaters: skipped",
    "Motor ripple: saved and in use",
    "Motor ripple: skipped",
    "Motor ripple: not kept, the old corrections are back after a restart",
}
# Put together from parts: what each looks like when whole
WHOLE = {
    "; nozzle heights ": ("nozzle heights T0 {}, T1 {}, T2 {}, T3 {}",),
    "T{}: {} mm{}": ("T{}: {} mm", "T{}: {} mm, was {} ({})"),
    "{} motor: {}.": ("{} motor: {} % less ripple than before.",
                      "{} motor: only {} % less ripple than before.",
                      "{} motor: it was smooth already."),
}
for tail in ("", ", and touch nothing"):
    LOOK = ("The carriage stands {} mm in front of T{}. Look from above and"
            " from the front: it must point straight at the middle of the"
            " tool, not to one side%s.")
    WHOLE.setdefault(LOOK % "{}", []).append(LOOK % tail)
for verb in ("has", "have"):
    NONE = ("{} %s no material set. The printed test heats each tool to its"
            " material's temperature: set the materials in the Filament step"
            " first, then run this step again.")
    WHOLE.setdefault(NONE % "{}", []).append(NONE % verb)
# The bed sensor's page of the setup wizard, in Fluidd and Mainsail only (on
# the screen the bowl has its own run), and the defaults setup.cfg replaces
OFFSETS_WEB = re.compile(
    r"[Bb]ed sensor|^There are two ways|for cleaning$|^Each tool prints a"
    r" small test|own sensor measures|^Every nozzle must be clean for"
    r"|^The nozzle is hot: |then printed test pieces|^Before going on$"
    r"|^Getting ready again$|^Heat each nozzle|^They are clean already$"
    r"|^Clean T\{\}|^T\{\} is clean$|^Clean the nozzles$"
    r"|^Paper test and printed test")

failures = []


def check(name, ok):
    print("%s: %s" % ("ok" if ok else "FAIL", name))
    if not ok:
        failures.append(name)


def template(text):
    return UNIT.sub("{}", VALUE.sub("{}", text).replace("%%", "%"))


def patches(folder):
    """The patches with the guided runs' sentences, in order"""
    return "\n".join(
        path.read_text() for path in sorted(
            (PATCHES / folder / "helixscreen").glob("*.patch"))
        if "kiln_run_text" in path.read_text()
        or "guided" in path.name)


def table():
    """The added sentences of kiln_run_text.cpp in every patch"""
    code = ""
    for part in re.split(r"^diff --git ", patches("shared"), flags=re.M):
        if part.startswith("a/src/ui/calibration/kiln_run_text.cpp"):
            code += "\n".join(line[1:] for line in part.splitlines()
                              if line.startswith("+") and line[1:2] != "+")
    return ["".join(json.loads('"%s"' % part) for part in
                    re.findall(r'"((?:[^"\\]|\\.)*)"', entry))
            for entry in re.findall(
                r'TR_NOOP\(((?:\s*"(?:[^"\\]|\\.)*")+)\)', code)]


def strings(path, only=None):
    """The string literals of a module (or of one function): no docstrings"""
    tree = ast.parse(path.read_text())
    if only is not None:
        tree = ast.Module([n for n in ast.walk(tree)
                           if isinstance(n, ast.FunctionDef)
                           and n.name in only], [])
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr)}
    for n in ast.walk(tree):
        if (isinstance(n, ast.Constant) and isinstance(n.value, str)
                and id(n) not in docs and " " in n.value.strip()
                and re.search(r"[a-z]{2}", n.value)):
            yield n.lineno, template(n.value)


known = table()
check("the table is there (%d sentences)" % (len(known),), len(known) > 200)
check("no sentence twice", len(set(known)) == len(known))

for name, only, skip in (
        ("creator5/extras/creator5_carriage.py", None, None),
        ("creator5/extras/creator5_ripple_calibrate.py",
         ("_step", "verdict"), None),
        ("common/extras/kiln_tool_offsets.py", None, OFFSETS_WEB)):
    missing = []
    for line, text in strings(KLIPPER / name, only):
        if (NOT_SHOWN.search(text) or text in CONSOLE
                or (skip is not None and skip.search(text))):
            continue
        # A part ("its height on the bowl") is inside a whole one
        if text in WHOLE:
            missing += ["%d: %s" % (line, w) for w in WHOLE[text]
                        if w not in known]
        elif text not in known and not any(
                text.strip() in k for k in known):
            missing.append("%d: %s" % (line, text))
    check("%s: every question is in the screen's table%s" % (
        name.split("/")[-1], "".join("\n     " + m for m in missing)),
        not missing)

setup = (KLIPPER / "creator5/setup.cfg").read_text()
check("setup.cfg's xy_text", re.search(r"^xy_text: (.*)$", setup, re.M)[1]
      in known)
missing = []
for m in re.finditer(r'MSG="action:prompt_(begin|text|button|footer_button)'
                     r' (.*)"$',
                     (KLIPPER / "creator5/print.cfg").read_text(), re.M):
    text = m[2].split("|")[0] if "button" in m[1] else m[2]
    # the part shown only outside a paused print: with it and without
    cases = [re.sub(r"\{'' if state == 'paused' else '([^']*)'\}", with_it,
                    text) for with_it in ("", r"\1")]
    for case in cases:
        case = re.sub(r"\{[^{}]*\}", "{}", case)
        if case not in known and case not in ("T{}{}", "OK"):
            missing.append(case)
check("print.cfg: every prompt is in the screen's table%s" % (
    "".join("\n     " + m for m in missing),), not missing)

russian = {}
for line in patches("shared").splitlines():
    m = re.match(r'^\+  ("(?:[^"\\]|\\.)*"): ("(?:[^"\\]|\\.)*")$', line)
    if m and re.search("[\u0400-\u04ff]", m[2]):
        russian[json.loads(m[1])] = json.loads(m[2])
check("the Russian texts are there (%d)" % (len(russian),),
      len(russian) > 200)
wrong = [k for k, v in russian.items() if k.count("{") != v.count("{")]
check("as many values in the Russian as in the English%s" % (
    "".join("\n     " + w for w in wrong),), not wrong)
# These were in the screen's catalog before
ELSEWHERE = {"Homing", "No", "Skip", "Save", "Repeat", "Not now",
             "Measure again", "Load T{}", "Start", "Abort"}
wrong = [k for k in known if k not in russian and k not in ELSEWHERE
         and re.search("[a-z]{2}", k)]     # "T0 {}, T1 {}" needs none
check("every sentence of the table has a Russian text%s" % (
    "".join("\n     " + w for w in wrong),), not wrong)

# A question has up to three texts; Cyrillic takes two bytes a letter. Cut short,
# a page can lose the warning at its end
room = int(re.findall(r"^\+.*kLongLen = (\d+);", patches("shared"),
                      re.M)[-1])
longest = sorted((len(russian[k].encode()) + 2 for k in known
                  if k in russian), reverse=True)[:3]
check("the three longest Russian texts fit on a page (%d of %d bytes)"
      % (sum(longest), room), sum(longest) < room)

print("%d failures" % (len(failures),) if failures else "all ok")
sys.exit(bool(failures))
