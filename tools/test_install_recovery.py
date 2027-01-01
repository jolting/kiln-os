#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The recovery OS after a first install from the stick
(S99ad5x-install-recovery with ad5x-update --install-recovery) on a made-up
printer: files stand in for the partitions, the scripts are the tree's with
/data, /dev, /run, /sys and /proc moved into a temporary folder.

The Creator 5 and the AD5X: stock in slot A is saved and replaced, the
installer's record and the list of the other saved files are kept; a write cut
short is finished at the next start and doesn't touch the saved stock; before
start-up has finished, and without a recovery image, nothing is written.

usage: python3 tools/test_install_recovery.py     needs mksquashfs, unsquashfs
"""
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(REPO, "buildroot/package")
X2600 = os.path.join(PKG, "flashforge-x2600")
PARTS = ("kernel", "rootfs", "kernel2", "rootfs2", "ota", "usershare", "userdata")
SIZE = 1 << 20
RECORD = "root_size=123\nroot_sha=abc\nroot_image=rootfs.squashfs\n"

# mount: unpacks the squashfs in the "partition"; dd: stops before its
# CUT-th write to slot A, as a power cut does
MOUNT = r"""#!/bin/sh
for d; do s=$t t=$d; done
[ "$(head -c 4 "$s")" = hsqs ] || exit 32
rm -rf "$t"; unsquashfs -q -n -d "$t" "$s" >/dev/null 2>&1
"""
UMOUNT = '#!/bin/sh\nrm -rf "$1"; mkdir "$1"\n'
DD = r"""#!/bin/sh
case "$*" in *of=*/mmcblk0p2*)
	n=$(($(cat "$T/writes" 2>/dev/null || echo 0) + 1)); echo $n > "$T/writes"
	[ "$n" != "${CUT:-0}" ] || { kill -9 $PPID; exit 1; } ;;
esac
exec /usr/bin/dd "$@"
"""


def sha(b):
    return hashlib.sha256(b).hexdigest()


def squash(files):
    d = tempfile.mkdtemp()
    for n, t in files.items():
        os.makedirs(os.path.dirname(os.path.join(d, "r", n)), exist_ok=True)
        with open(os.path.join(d, "r", n), "w") as f:
            f.write(t)
    subprocess.run(["mksquashfs", d + "/r", d + "/o", "-noappend", "-quiet", "-no-progress"], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(d + "/o", "rb") as f:
        b = f.read()
    shutil.rmtree(d)
    return b[:struct.unpack("<Q", b[40:48])[0]]     # without the padding


def uimage(body):
    h = struct.pack(">7I4B32s", 0x27051956, 0, 0, len(body), 0x80f00000, 0x80f00000, zlib.crc32(body), 5, 5, 2, 0,
                    b"Linux-5.10.186+")
    return h[:4] + struct.pack(">I", zlib.crc32(h)) + h[8:] + body


STOCK = squash({"usr/prog/x": "stock", "etc/ota_bin/ota_local_method.sh": "stock"})
RECOVERY = squash({"etc/ad5x-recovery": "", "etc/ad5x-recovery-id": "1",
                   "bin/x": "".join(sha(b"%d" % i) for i in range(999))})
KERNEL = uimage(b"stock kernel" * 999)


class Printer:
    def __init__(self, top, name):
        self.T = T = top
        for d in ("dev", "run", "proc/sys/vm", "data/ad5x/install", "data/ad5x/stock", "lib", "bin", "stubs", "etc"):
            os.makedirs(os.path.join(T, d))
        with open(self.j("dev/mmcblk0"), "wb") as f:
            f.write(b"\0" * 34 * 512 + b"U-Boot SPL 2013.07-00437\0".ljust(48 * 512, b"\0"))
        for i, n in enumerate(PARTS, 1):
            os.makedirs(self.j("sys/class/block/mmcblk0p%d" % i))
            self.w("sys/class/block/mmcblk0p%d/uevent" % i, "DEVNAME=mmcblk0p%d\nPARTNAME=%s\n" % (i, n))
            self.w("sys/class/block/mmcblk0p%d/size" % i, "%d\n" % (SIZE // 512))
            self.w("dev/mmcblk0p%d" % i, b"\0" * SIZE)
        self.part(1, KERNEL), self.part(3, KERNEL), self.part(2, STOCK)
        self.part(5, b"ota:kernel2\n")
        self.w("proc/cmdline", "console=ttyS0 root=%s/dev/mmcblk0p4 ro\n" % T)
        self.w("proc/mounts", "")
        self.w("etc/ad5x-release", "Kiln OS\n")
        self.w("run/ad5x-booted", "")
        for src, dst in (("flashforge-x2600/lib/slot.sh", "lib"), ("flashforge-x2600/lib/uboot.sh", "lib"),
                         ("kiln-system/lib/kiln-package.sh", "lib"), ("kiln-system/lib/printer.sh", "lib"),
                         ("flashforge-x2600/bin/ad5x-update", "bin"),
                         ("flashforge-x2600/init.d/S99ad5x-install-recovery", "bin")):
            with open(os.path.join(PKG, src)) as f:
                t = f.read()
            t = re.sub(r"(?<![\w$}./])/(data|dev(?!/null|/zero)|run|sys|proc|etc)/", T + r"/\1/", t)
            self.w(os.path.join(dst, os.path.basename(src)), t)
        for n, t in (("mount", MOUNT), ("umount", UMOUNT), ("dd", DD), ("sync", "#!/bin/sh\n"),
                     ("ad5x-update", '#!/bin/sh\nexec sh "$T/bin/ad5x-update" "$@"\n')):
            self.w("stubs/" + n, t)
            os.chmod(self.j("stubs/" + n), 0o755)
        os.makedirs(self.j("etc/kiln"))
        self.w("etc/kiln/device.json", '{"id": "%s"}\n' % name)
        # what the installer leaves
        self.w("data/ad5x/install/state", RECORD + "state=flag-set\n" if name == "creator5" else "state=flag-set\n")
        self.w("data/ad5x/install/recovery.squashfs", RECOVERY)
        self.w("data/ad5x/install/recovery.sha256", sha(RECOVERY) + "  recovery.squashfs\n")
        sums = ["%s  rootfs.squashfs" % sha(STOCK), "%s  kernel.img" % sha(KERNEL.ljust(SIZE, b"\0"))]
        if name == "creator5":
            self.w("data/ad5x/stock/kernel2.img", b"older kernel")
            sums.append("%s  kernel2.img" % sha(b"older kernel"))
        self.w("data/ad5x/stock/SHA256SUMS", "\n".join(sums) + "\n")

    def j(self, p):
        return os.path.join(self.T, p)

    def w(self, p, t):
        with open(self.j(p), "wb") as f:
            f.write(t if isinstance(t, bytes) else t.encode())

    def r(self, p):
        if not os.path.exists(self.j(p)):
            return None
        with open(self.j(p), "rb") as f:
            return f.read()

    def part(self, n, b):
        with open(self.j("dev/mmcblk0p%d" % n), "r+b") as f:
            f.write(b)

    def start(self, cut=0):
        """One complete start of Kiln OS; waits for the background write"""
        for f in ("writes", "run/ad5x-recovery-write.pid"):
            if os.path.exists(self.j(f)):
                os.remove(self.j(f))
        def ends():
            log = (self.r("data/ad5x/install/install.log") or b"").decode()
            return log, len(re.findall(r"install-recovery: (?:OK|FAILED)", log))
        had = ends()[1]
        env = dict(os.environ, T=self.T, CUT=str(cut), AD5X_LIB=self.j("lib"), AD5X_SLOT_A_LOCK=self.j("run/lock"),
                   PATH=self.j("stubs") + ":" + os.environ["PATH"])
        out = subprocess.run(["sh", self.j("bin/S99ad5x-install-recovery"), "start"], env=env, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, check=False).stdout
        for _ in range(300):
            log, n = ends()
            if "in the background" not in out or n > had:
                break
            time.sleep(.1)
        return out + log

    def sums(self):
        d = self.j("data/ad5x/stock")
        return subprocess.run(["sha256sum", "-c", "--quiet", "SHA256SUMS"], cwd=d, check=False).returncode


class Recovery(unittest.TestCase):
    def setUp(self):
        self.T = tempfile.mkdtemp(prefix="instrec")
        self.addCleanup(shutil.rmtree, self.T)

    def printer(self, name, run=""):
        return Printer(os.path.join(self.T, name + run), name)

    def done(self, p, log):
        self.assertTrue(p.r("dev/mmcblk0p2").startswith(RECOVERY), log)
        self.assertTrue(p.r("data/ad5x/stock/rootfs.squashfs") == STOCK)
        self.assertEqual(p.r("data/ad5x/stock/kernel.img")[:len(KERNEL)], KERNEL)
        self.assertEqual(p.sums(), 0)
        self.assertEqual(p.r("dev/mmcblk0p5")[:12], b"ota:kernel2\n", "the flag stays")
        self.assertIsNone(p.r("data/ad5x/install/recovery.squashfs"))

    def test_creator5(self):
        p = self.printer("creator5")
        self.done(p, p.start())
        self.assertEqual(p.r("data/ad5x/install/state").decode(), RECORD + "state=done\n")
        self.assertIn(b"kernel2.img", p.r("data/ad5x/stock/SHA256SUMS"))

    def test_ad5x(self):
        p = self.printer("ad5x")
        self.done(p, p.start())
        self.assertEqual(p.r("data/ad5x/install/state"), b"state=done\n")
        self.assertEqual(len(p.r("data/ad5x/stock/SHA256SUMS").split(b"\n")), 3)

    def test_cut_short(self):
        for cut in (1, 2, 3):
            with self.subTest(cut=cut):
                p = self.printer("creator5", str(cut))
                p.start(cut)
                self.assertIsNotNone(p.r("data/ad5x/install/recovery.squashfs"))
                self.assertTrue(p.r("data/ad5x/stock/rootfs.squashfs") == STOCK)
                self.assertNotEqual(p.r("dev/mmcblk0p2")[:len(RECOVERY)], RECOVERY)
                self.done(p, p.start())
                self.assertEqual(p.r("data/ad5x/install/state").decode(), RECORD + "state=done\n")

    def test_start_not_finished(self):
        p = self.printer("creator5")
        p.part(5, b"ota:kernel\n\0")
        p.start()
        self.assertEqual(p.r("dev/mmcblk0p2")[:len(STOCK)], STOCK)

    def test_no_recovery_image(self):
        """Installed over SSH, from the bundle without one: stock stays"""
        p = self.printer("creator5")
        os.remove(p.j("data/ad5x/install/recovery.squashfs"))
        p.start()
        self.assertEqual(p.r("dev/mmcblk0p2")[:len(STOCK)], STOCK)
        self.assertEqual(p.r("data/ad5x/install/state").decode(), RECORD + "state=done\n")


if __name__ == "__main__":
    for tool in ("mksquashfs", "unsquashfs"):
        if not shutil.which(tool):
            print("skipped: no " + tool)
            sys.exit(0)
    unittest.main()
