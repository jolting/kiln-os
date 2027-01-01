#!/usr/bin/env python3
"""The root update agent's device mode (S68ad5x-update-agent on a printer
other than the AD5X): the screen's and the web interfaces' reboot, shutdown
and service buttons. And ad5x-stock-copy with a Creator 5 whose two slots
held different systems. In a temporary folder, with stand-ins for what
reboots or restarts.

usage: python3 tools/test_agent_device.py
"""
import hashlib
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "buildroot", "package")
AGENT = os.path.join(PKG, "kiln-system", "init.d", "S68ad5x-update-agent")
COPY = os.path.join(PKG, "ad5x-system", "bin", "ad5x-stock-copy")
fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print("%s %s" % ("ok  " if ok else "FAIL", name))


def script(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + text)
    os.chmod(path, 0o755)


def agent(request, text="", state="standby", uptime="1000",
          klippy="ready", flash=None):
    """One round with this request waiting: the answer, and what ran"""
    with tempfile.TemporaryDirectory() as t:
        inbox = os.path.join(t, "data", "ad5x", "kiln-update")
        os.makedirs(inbox)
        os.makedirs(os.path.join(t, "data", "ad5x", "kiln-log"))
        os.makedirs(os.path.join(t, "dev"))
        for name in ("dev/root-agent", "ran"):
            open(os.path.join(t, name), "w").close()
        with open(os.path.join(t, "device.json"), "w") as f:
            f.write('{\n  "id": "creator5"\n}\n')
        for name in ("reboot", "poweroff", "sync", "sleep"):
            script(os.path.join(t, "bin", name),
                   'echo "%s" >> %s/ran\n' % (name, t))
        # (uptime_s reads /proc/uptime with cut)
        script(os.path.join(t, "bin", "cut"), 'case "$*" in\n'
               '*/proc/uptime*) echo %s ;;\n'
               '*) exec /usr/bin/cut "$@" ;;\nesac\n' % (uptime,))
        script(os.path.join(t, "bin", "wget"), 'case "$*" in\n'
               '*print_stats*) echo \'{"state": "%s"}\' ;;\n'
               '*) echo \'{"klippy_state": "%s"}\' ;;\nesac\n' % (state, klippy))
        script(os.path.join(t, "init.d", "S61klipper"),
               'echo "klipper $1" >> %s/ran\n' % (t,))
        lib = os.path.join(t, "lib")
        os.makedirs(lib)
        for name in ("printer.sh", "apps.sh"):
            os.symlink(os.path.join(PKG, "kiln-system", "lib", name),
                       os.path.join(lib, name))
        pids = [os.path.join(t, n) for n in ("t1.pid", "adxl.pid")]
        for path, pid in zip(pids, flash or ()):
            if pid is not None:
                with open(path, "w") as f:
                    f.write("%s\n" % (pid,))
        with open(os.path.join(inbox, request), "w") as f:
            f.write(text)
        env = dict(os.environ, PATH=os.path.join(t, "bin") + ":"
                   + os.environ["PATH"], AD5X_LIB=lib,
                   AD5X_DATA=os.path.join(t, "data"),
                   AD5X_INITD=os.path.join(t, "init.d"),
                   AD5X_POWEROFF_MARK=os.path.join(t, "off"),
                   KILN_DEVICE_JSON=os.path.join(t, "device.json"),
                   KILN_FLASH_PIDS=" ".join(pids),
                   KILN_DEVICE_DIR=os.path.join(t, "dev"))
        r = subprocess.run(["sh", AGENT, "once"], env=env,
                           capture_output=True, text=True, timeout=60)
        said = ""
        if os.path.isfile(os.path.join(inbox, "status")):
            said = open(os.path.join(inbox, "status")).read().strip()
        ran = [x for x in open(os.path.join(t, "ran")).read().split("\n")
               if x and x not in ("sync", "sleep")]
        left = os.path.exists(os.path.join(inbox, request))
        return said or r.stderr.strip()[-200:], ran, left


said, ran, left = agent("reboot")
check("Reboot: answered and done (%s; %s)" % (said, ran),
      said == "rebooting" and ran == ["reboot"] and not left)
said, ran, left = agent("shutdown")
check("Shutdown: answered and done (%s; %s)" % (said, ran),
      said == "shutting down" and ran == ["poweroff"] and not left)
said, ran, left = agent("reboot", state="printing")
check("Reboot while a print runs: refused (%s)" % (said,),
      "print is running" in said and not ran and not left)
for what, text in (("reboot", ""), ("shutdown", ""),
                   ("service", "restart klipper\n")):
    for flash in ((os.getpid(), None), (None, os.getpid())):
        said, ran, left = agent(what, text, klippy="disconnected",
                                flash=flash)
        check("%s while a board is written, Klipper stopped: refused (%s)"
              % (what, said), "being written" in said and not ran)
said, ran, left = agent("reboot", klippy="disconnected",
                        flash=(99999999, ""))
check("Reboot with markers left by a write that ended: done (%s)" % (said,),
      said == "rebooting" and ran == ["reboot"])
said, ran, left = agent("reboot", uptime="470")
check("Reboot 470 s after the start: refused (%s)" % (said,),
      "start-up has not finished" in said and not ran)
said, ran, left = agent("reboot", uptime="60")
check("Reboot right after the start: refused, an update may not be confirmed"
      " yet (%s)" % (said,), "start-up has not finished" in said and not ran)
said, ran, left = agent("service", "restart klipper\n")
check("Restart Klipper: done (%s; %s)" % (said, ran),
      said == "done: restarted klipper" and ran == ["klipper restart"])
said, ran, left = agent("service", "restart sshd\n")
check("a service it doesn't know: refused (%s)" % (said,),
      said == "failed: bad request" and not ran)


def stock_copy(two):
    with tempfile.TemporaryDirectory() as t:
        src = os.path.join(t, "data", "ad5x", "stock")
        dest = os.path.join(t, "stick")
        os.makedirs(src)
        os.makedirs(dest)
        names = ["rootfs.squashfs", "kernel.img", "kernel2.img"] + (
            ["rootfs2.squashfs"] if two else [])
        with open(os.path.join(src, "SHA256SUMS"), "w") as sums:
            for name in names:
                data = name.encode() * 1000
                with open(os.path.join(src, name), "wb") as f:
                    f.write(data)
                sums.write("%s  %s\n" % (hashlib.sha256(data).hexdigest(),
                                         name))
        script(os.path.join(t, "bin", "sync"), ":\n")
        env = dict(os.environ, AD5X_DATA=os.path.join(t, "data"),
                   PATH=os.path.join(t, "bin") + ":" + os.environ["PATH"],
                   AD5X_SYS=t, AD5X_RUN=os.path.join(t, "run"))
        r = subprocess.run(["sh", COPY, dest], env=env, capture_output=True,
                           text=True, timeout=60)
        got = sorted(n for d in os.walk(dest) for n in d[2])
        return r.returncode, r.stdout + r.stderr, got, names


for two in (False, True):
    rc, said, got, names = stock_copy(two)
    check("the stock copy, %s: every saved file (%s)" % (
        "two different slots" if two else "two equal slots",
        said.strip().split("\n")[-1][-120:]),
        rc == 0 and set(names) <= set(got))
print("%d failed" % fails if fails else "all passed")
raise SystemExit(bool(fails))
