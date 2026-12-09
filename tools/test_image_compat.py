#!/usr/bin/env python3
"""Image compatibility (docs/printers.md, "Image compatibility"): an image's
boards (its description's KILN_DT_COMPATIBLE, KILN_DT_KNOWN) against the
running board's /proc/device-tree/compatible.

- The rule's three copies agree on one table: lib/printer.sh's
  kiln_dt_verdict, the update script's swu_dt_verdict (ad5x-slot-b.sh,
  which runs on whichever recovery OS is installed) and the Creator 5
  installer's dt_verdict (c5-install.sh, which runs on stock).
- lib/printer.sh kiln_dt_check: match, mismatch, the boards that name no
  Kiln printer, skipped under Flashforge's 5.10 and in USB test mode, an
  image description without a list, no variable left.
- The AD5X's update script, preinst, against its copy from before the
  check (test_image_compat/ad5x-slot-b.sh.fa31a79), on the AD5X's real
  device trees (Kiln's 6.6 and the mainline 7.3: "flashforge,ad5x",
  "ingenic,x2600"; Flashforge's 5.10: "ingenic,x2600" alone; one with a
  string no Kiln printer has; none readable, as in USB test mode) with
  every package an AD5X takes today (no data beyond the sizes, as every
  package before this change) and every one make_swu.sh makes of an AD5X
  root now: each reaches the same next step with the same status and
  output. A Creator 5 package is refused on each of them (by the tree on
  Kiln's kernels, by the codename elsewhere); an AD5X package on the
  Creator 5's tree too. The recovery OS runs no other check of its own.
- tools/make_swu.sh on squashfs roots made here (mksquashfs, unsquashfs):
  an AD5X root with the build's description gives its boards and
  codename in the script's data (and in a --zip's image.meta); an older
  AD5X root none; a Creator 5 root is refused as before. The .swu's own
  script with that data passes on the AD5X's trees. ad5x-zip-to-swu
  turns the zip into the same data; mk-sw-description.sh refuses other
  keys and characters (the data reaches a shell).

usage: python3 tools/test_image_compat.py [--shell SH]
Needs a POSIX shell; for the make_swu.sh part also mksquashfs, unsquashfs,
cpio, zip and unzip (skipped without them). Not as root.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD = os.path.join(ROOT, "buildroot", "board")
PRINTER_SH = os.path.join(ROOT, "buildroot/package/ad5x-system/lib/printer.sh")
SWU_DIR = os.path.join(ROOT, "buildroot/package/ad5x-recovery/swupdate")
SLOT_B = os.path.join(SWU_DIR, "ad5x-slot-b.sh")
SLOT_B_OLD = os.path.join(ROOT, "tools/test_image_compat",
                          "ad5x-slot-b.sh.fa31a79")
GEN = os.path.join(SWU_DIR, "mk-sw-description.sh")
ZIP2SWU = os.path.join(ROOT, "buildroot/package/ad5x-recovery/bin",
                       "ad5x-zip-to-swu")
C5_INSTALL = os.path.join(ROOT, "tools/install/creator5/c5-install.sh")
MAKE_SWU = os.path.join(ROOT, "tools/make_swu.sh")

# The AD5X's device trees as its kernels report them: Kiln's 6.6
# (kernel-ingenic66/ad5x.dts) and the mainline 7.3 (kernel-mainline
# patch 0028) the same; Flashforge's 5.10 only the SoC (docs/install.md);
# a made-up stock tree with a string no Kiln printer has; none (USB test
# mode under a stock kernel, or /proc/device-tree unreadable)
AD5X_TREES = {
    "Kiln's 6.6 / mainline 7.3": b"flashforge,ad5x\0ingenic,x2600\0",
    "Flashforge's 5.10": b"ingenic,x2600\0",
    "a stock tree with other strings": b"ingenic,x2600\0ingenic,halley6\0",
    "no tree": None,
}
C5_TREE = b"flashforge,creator5\0ingenic,x2600\0"

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def desc(printer):
    """the merged description the build writes (board/common/post-build.sh)"""
    out = subprocess.run(
        ["sh", "-c", '. "$1/common/printer-desc.sh"; kiln_desc_merge "$1" "$2"',
         "sh", BOARD, printer], capture_output=True, text=True,
        check=True).stdout
    return "# Kiln OS printer description: %s\n%s" % (printer, out)


def desc_value(text, key):
    m = re.search(r"^%s='([^']*)'" % key, text, re.M)
    return m.group(1) if m else ""


def function(path, name):
    """a shell function's text from PATH (NAME() { ... } up to a line '}')"""
    with open(path) as f:
        text = f.read()
    m = re.search(r"^%s\(\) \{\n.*?^\}\n" % re.escape(name), text, re.M | re.S)
    return m.group(0)


# ----------------------------------------------------------------- the rule
AD5X, C5 = "flashforge,ad5x", "flashforge,creator5"
KNOWN = "%s %s" % (AD5X, C5)
TABLE = [
    (AD5X, KNOWN, "flashforge,ad5x ingenic,x2600", "match"),
    (AD5X, KNOWN, "flashforge,creator5 ingenic,x2600", "mismatch"),
    (AD5X, KNOWN, "ingenic,x2600", "unknown"),
    (AD5X, KNOWN, "ingenic,x2600 ingenic,halley6", "unknown"),
    (AD5X, KNOWN, "", "unknown"),
    (AD5X, "", "flashforge,creator5 ingenic,x2600", "unknown"),
    (C5, KNOWN, "flashforge,creator5 ingenic,x2600", "match"),
    (C5, KNOWN, "flashforge,ad5x ingenic,x2600", "mismatch"),
    ("%s flashforge,ad5x-v2" % AD5X, KNOWN, "flashforge,ad5x-v2 ingenic,x2600",
     "match"),
    (AD5X, KNOWN, "flashforge,ad5xx ingenic,x2600", "unknown"),
    (AD5X, KNOWN, "xflashforge,creator5", "unknown"),
    (AD5X, KNOWN, "ingenic,x2600 flashforge,ad5x", "match"),
    ("", KNOWN, "flashforge,ad5x", "mismatch"),
]
STATUS = {"match": 0, "mismatch": 1, "unknown": 2}


def test_rule(shell, tmp):
    copies = {
        "lib/printer.sh": '. "%s"\n' % PRINTER_SH,
        "ad5x-slot-b.sh": function(SLOT_B, "swu_dt_verdict"),
        "c5-install.sh": function(C5_INSTALL, "dt_verdict"),
    }
    names = {"lib/printer.sh": "kiln_dt_verdict",
             "ad5x-slot-b.sh": "swu_dt_verdict", "c5-install.sh": "dt_verdict"}
    for label, text in copies.items():
        bad = []
        for lst, known, board, want in TABLE:
            p = subprocess.run(
                [shell, "-c", text + '\n%s "$1" "$2" "$3"; echo "rc=$?"'
                 % names[label], "sh", lst, known, board],
                capture_output=True, text=True, check=False, cwd=tmp)
            got = p.stdout.split()
            if got != [want, "rc=%d" % STATUS[want]]:
                bad.append("%r %r %r: %r, want %s" % (lst, known, board,
                                                      got, want))
        check("the rule, %s: %d cases" % (label, len(TABLE)), not bad,
              "\n".join(bad))
    # a glob in a board string stays text (the board is read as text)
    open(os.path.join(tmp, "flashforge,ad5x"), "w").close()
    p = subprocess.run([shell, "-c",
                        '. "$1"; kiln_dt_verdict "$2" "" "flashforge,ad5?"',
                        "sh", PRINTER_SH, C5], capture_output=True, text=True,
                       check=False, cwd=tmp)
    check("the rule: a pattern in the board's strings matches nothing",
          p.stdout.strip() == "unknown", p.stdout)


# ------------------------------------------------- lib/printer.sh's check
def test_printer_sh(shell, tmp):
    descs = {p: os.path.join(tmp, "desc." + p.replace("/", "-"))
             for p in ("ad5x", "creator5", "creator5/creator5-pro")}
    for p, f in descs.items():
        with open(f, "w") as fh:
            fh.write(desc(p))
    nolist = os.path.join(tmp, "desc.nolist")
    with open(nolist, "w") as fh:
        fh.write(re.sub(r"^KILN_DT_COMPATIBLE=.*$", "KILN_DT_COMPATIBLE=''",
                        desc("ad5x"), flags=re.M))
    noknown = os.path.join(tmp, "desc.noknown")
    with open(noknown, "w") as fh:
        fh.write(re.sub(r"^KILN_DT_KNOWN=.*\n", "", desc("ad5x"), flags=re.M))

    def run(descf, tree, kernel="own", usb=""):
        dt = os.path.join(tmp, "dt")
        shutil.rmtree(dt, ignore_errors=True)
        os.makedirs(dt)
        if tree is not None:
            with open(os.path.join(dt, "compatible"), "wb") as fh:
                fh.write(tree)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
               "KILN_OS_RELEASE": os.path.join(tmp, "missing"),
               "KILN_PRINTER_DESC": descf, "KILN_DT": dt,
               "AD5X_KERNEL": kernel}
        if usb:
            env["AD5X_USB"] = usb
        p = subprocess.run(
            [shell, "-c", '. "$1"; kiln_dt_check; echo "rc=$?"; '
             'echo "left=${kiln_l-}${kiln_dl-}${kiln_db-}"', "sh", PRINTER_SH],
            env=env, capture_output=True, text=True, check=False)
        return p.stdout.splitlines()

    cases = [
        ("AD5X image, Kiln's 6.6", descs["ad5x"],
         AD5X_TREES["Kiln's 6.6 / mainline 7.3"],
         "own", "", "is this image's (flashforge,ad5x)", 0),
        ("AD5X image, a Creator 5 tree", descs["ad5x"], C5_TREE, "own", "",
         "MISMATCH: 'flashforge,creator5 ingenic,x2600' is another "
         "printer's", 1),
        ("AD5X image, Flashforge's 5.10", descs["ad5x"], b"ingenic,x2600\0",
         "stock", "", "not checked (Flashforge's 5.10 kernel)", 0),
        ("AD5X image, a 5.10 kernel release", descs["ad5x"], C5_TREE,
         "5.10.186+", "", "not checked (Flashforge's 5.10 kernel)", 0),
        ("AD5X image, USB test mode", descs["ad5x"], C5_TREE, "own", "1",
         "not checked (USB test mode)", 0),
        ("AD5X image, a tree that names no Kiln printer", descs["ad5x"],
         b"ingenic,x2600\0", "own", "",
         "'ingenic,x2600' names no Kiln printer", 0),
        ("AD5X image, no tree", descs["ad5x"], None, "own", "",
         "'unreadable' names no Kiln printer", 0),
        ("Creator 5 image, its tree", descs["creator5"], C5_TREE, "own", "",
         "is this image's (flashforge,creator5)", 0),
        ("Creator 5 image, the AD5X's tree", descs["creator5"],
         AD5X_TREES["Kiln's 6.6 / mainline 7.3"], "own", "", "MISMATCH", 1),
        ("5 Pro unit description, the Creator 5's tree",
         descs["creator5/creator5-pro"], C5_TREE, "own", "",
         "is this image's", 0),
        ("a description without a list", nolist, C5_TREE, "own", "",
         "not checked (no KILN_DT_COMPATIBLE", 0),
        ("no description", os.path.join(tmp, "missing"), C5_TREE, "own", "",
         "not checked (no KILN_DT_COMPATIBLE", 0),
        ("a description without KILN_DT_KNOWN", noknown, C5_TREE, "own", "",
         "names no Kiln printer", 0),
    ]
    for name, descf, tree, kernel, usb, want, rc in cases:
        out = run(descf, tree, kernel, usb)
        check("kiln_dt_check: %s" % name,
              len(out) == 3 and want in out[0] and out[1] == "rc=%d" % rc
              and out[2] == "left=", out)


# ------------------------------------------------ the AD5X's update script
STUB = r'''
AD5X_DATA=$STUB_DATA
AD5X_RUN=$STUB_DATA/run
AD5X_DEV=$STUB_DATA/dev
rc_slot() { echo A; }
rc_root() { echo /dev/mmcblk0p2; }
# the step after the checks before it: every run that gets here stops here
rc_spl_ok() { return 1; }
'''
NEXT = "GPT entry rootfs2 differs from the SPL table"
DATA = ["rootfs_size=1000", "rootfs_sha256=" + "0" * 64]


def preinst(shell, tmp, script, tree, words):
    lib = os.path.join(tmp, "rlib")
    os.makedirs(os.path.join(lib, "data"), exist_ok=True)
    with open(os.path.join(lib, "recovery.sh"), "w") as f:
        f.write(STUB)
    dt = os.path.join(tmp, "sdt")
    shutil.rmtree(dt, ignore_errors=True)
    os.makedirs(dt)
    if tree is not None:
        with open(os.path.join(dt, "compatible"), "wb") as f:
            f.write(tree)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "AD5X_RECOVERY_LIB": lib, "STUB_DATA": os.path.join(lib, "data"),
           "AD5X_DT": dt}
    p = subprocess.run([shell, script, "preinst"] + DATA + words, env=env,
                       capture_output=True, text=True, check=False)
    return p.returncode, p.stdout, p.stderr


def meta_words(printer, codename):
    d = desc(printer)
    return ["dt_compatible="
            + desc_value(d, "KILN_DT_COMPATIBLE").replace(" ", ":"),
            "dt_known=" + desc_value(d, "KILN_DT_KNOWN").replace(" ", ":"),
            "codename=" + codename]


def test_slot_b(shell, tmp):
    ad5x_new = meta_words("ad5x", "AD5X")
    packages = {
        "a package from before (sizes only)": [],
        "an AD5X package (boards, codename)": ad5x_new,
        "an AD5X package (codename only)": ["codename=AD5X"],
        "an AD5X package (boards only)": ad5x_new[:2],
    }
    check("the AD5X package's data", ad5x_new == [
        "dt_compatible=flashforge,ad5x",
        "dt_known=flashforge,ad5x:flashforge,creator5", "codename=AD5X"],
          ad5x_new)
    for tname, tree in AD5X_TREES.items():
        for pname, words in packages.items():
            old = preinst(shell, tmp, SLOT_B_OLD, tree, [])
            new = preinst(shell, tmp, SLOT_B, tree, words)
            # the new script says which board matched: one more line
            new_out = "\n".join(ln for ln in new[1].splitlines()
                                if "one of this update's boards" not in ln)
            check("AD5X, %s, %s: taken as before (same next step, status, "
                  "output)" % (tname, pname),
                  NEXT in old[2] and NEXT in new[2] and new[0] == old[0] == 1
                  and new[2] == old[2] and new_out.strip() == old[1].strip(),
                  "old %r\nnew %r" % (old, new))
    c5 = meta_words("creator5", "Creator5")
    for tname, tree in AD5X_TREES.items():
        rc, out, err = preinst(shell, tmp, SLOT_B, tree, c5)
        why = ("another printer's" if tree and b"flashforge,ad5x" in tree
               else "a Creator5 root, not an AD5X's")
        check("AD5X, %s: a Creator 5 package refused (%s)" % (tname, why),
              rc == 1 and why in err and NEXT not in err, (rc, out, err))
        rc, out, err = preinst(shell, tmp, SLOT_B, tree, ["codename=Creator5"])
        check("AD5X, %s: a Creator 5 package without boards refused by "
              "codename" % tname,
              rc == 1 and "a Creator5 root" in err and NEXT not in err,
              (rc, out, err))
    rc, out, err = preinst(shell, tmp, SLOT_B, C5_TREE, ad5x_new)
    check("Creator 5's tree: an AD5X package refused",
          rc == 1 and "this update is for flashforge,ad5x; this printer's "
          "device tree is 'flashforge,creator5 ingenic,x2600', another "
          "printer's" in err, (rc, out, err))
    # a list match wins over nothing else: the codename is the fallback's
    rc, out, err = preinst(shell, tmp, SLOT_B,
                           AD5X_TREES["Kiln's 6.6 / mainline 7.3"],
                           ad5x_new[:2] + ["codename="])
    check("AD5X: an empty codename is no codename", NEXT in err, err)
    # the old script ignores the new words: a new package on an old
    # recovery's copy (zips) goes as before
    old = preinst(shell, tmp, SLOT_B_OLD, AD5X_TREES["Flashforge's 5.10"], c5)
    check("the old script ignores the new data words", NEXT in old[2], old)


# ------------------------------------------------- make_swu.sh, zips
def squashfs(tmp, name, files):
    d = os.path.join(tmp, name + ".d")
    for p, data in files.items():
        f = os.path.join(d, p)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as fh:
            fh.write(data)
    os.symlink("bin/busybox", os.path.join(d, "linuxrc"))
    out = os.path.join(tmp, name + ".squashfs")
    subprocess.run(["mksquashfs", d, out, "-noappend", "-quiet",
                    "-all-root"], check=True, capture_output=True)
    return out


def sw_description(swu, tmp):
    d = tempfile.mkdtemp(dir=tmp)
    with open(swu, "rb") as f:
        subprocess.run(["cpio", "-i", "--quiet", "sw-description",
                        "ad5x-slot-b.sh"], stdin=f, cwd=d, check=True)
    with open(os.path.join(d, "sw-description")) as f:
        text = f.read()
    m = re.search(r'data = "([^"]*)"', text)
    return m.group(1).split(), os.path.join(d, "ad5x-slot-b.sh")


def test_make_swu(shell, tmp):
    need = ("mksquashfs", "unsquashfs", "cpio", "zip", "unzip")
    missing = [t for t in need if not shutil.which(t)]
    if missing:
        print("skip make_swu.sh: no %s" % " ".join(missing))
        return
    base = {"etc/ad5x-release": "Kiln OS v9.9.9 (test)\n"}
    osr = 'NAME="Kiln OS"\nVERSION_CODENAME="%s"\n'
    roots = {
        "ad5x": squashfs(tmp, "ad5x", dict(base, **{
            "usr/lib/os-release": osr % "AD5X",
            "usr/share/kiln/printer.conf": desc("ad5x")})),
        "old": squashfs(tmp, "old", dict(base, **{
            "usr/lib/os-release": 'NAME="Kiln OS"\n'})),
        "creator5": squashfs(tmp, "creator5", dict(base, **{
            "usr/lib/os-release": osr % "Creator5",
            "usr/share/kiln/printer.conf": desc("creator5")})),
    }
    env = dict(os.environ, AD5X_SWU_KEY=os.path.join(tmp, "nokey.pem"))
    want = {"ad5x": meta_words("ad5x", "AD5X"), "old": []}
    for name in ("ad5x", "old"):
        out = os.path.join(tmp, name + ".swu")
        p = subprocess.run(["bash", MAKE_SWU, "-r", roots[name], "-V", "t1",
                            "-o", out, "--both"], env=env, cwd=tmp,
                           capture_output=True, text=True, check=False)
        check("make_swu.sh: the %s root, .swu and .zip" % name,
              p.returncode == 0 and os.path.exists(out), p.stdout + p.stderr)
        if p.returncode:
            continue
        words, script = sw_description(out, tmp)
        check("make_swu.sh: the %s root's data" % name,
              words[:2] == ["rootfs_size=%d" % os.path.getsize(roots[name]),
                            words[1]] and words[2:] == want[name], words)
        with open(script) as f, open(SLOT_B) as g:
            check("make_swu.sh: the %s package carries ad5x-slot-b.sh" % name,
                  f.read() == g.read())
        for tname, tree in AD5X_TREES.items():
            rc, so, se = preinst(shell, tmp, script, tree, words[2:])
            check("the %s package's script on the AD5X, %s: taken"
                  % (name, tname), NEXT in se, (rc, so, se))
        # the zip: its image.meta, then the recovery OS's conversion
        z = out[:-4] + ".zip"
        p = subprocess.run(["unzip", "-l", z], capture_output=True, text=True,
                           check=False)
        has_meta = " image.meta\n" in p.stdout
        check("make_swu.sh --zip: the %s root %s image.meta"
              % (name, "has" if want[name] else "has no"),
              has_meta == bool(want[name]), p.stdout)
        lib = os.path.join(tmp, "zlib")
        os.makedirs(lib, exist_ok=True)
        shutil.copy(SLOT_B, lib)
        shutil.copy(GEN, lib)
        data = os.path.join(tmp, "zdata")
        os.makedirs(os.path.join(data, "ad5x", "update"), exist_ok=True)
        conv = os.path.join(tmp, name + ".from-zip.swu")
        p = subprocess.run([shell, ZIP2SWU, z, conv],
                           env=dict(os.environ, AD5X_RECOVERY_LIB=lib,
                                    AD5X_DATA=data),
                           capture_output=True, text=True, check=False)
        check("ad5x-zip-to-swu: the %s zip" % name, p.returncode == 0,
              p.stdout + p.stderr)
        if p.returncode == 0:
            zwords, _ = sw_description(conv, tmp)
            check("ad5x-zip-to-swu: the %s zip's data as the .swu's" % name,
                  zwords[2:] == want[name], zwords)
    p = subprocess.run(["bash", MAKE_SWU, "-r", roots["creator5"], "-V", "t1",
                        "-o", os.path.join(tmp, "c5.swu")], env=env, cwd=tmp,
                       capture_output=True, text=True, check=False)
    check("make_swu.sh: a Creator 5 root refused, as before",
          p.returncode != 0 and "a Creator5 root, not an AD5X's" in p.stderr
          and not os.path.exists(os.path.join(tmp, "c5.swu")), p.stderr)
    # mk-sw-description.sh: only the three keys, only safe characters
    f = os.path.join(tmp, "f")
    with open(f, "w") as fh:
        fh.write("x")
    for meta, ok in (("dt_compatible=flashforge,ad5x codename=AD5X", True),
                     ("dt_compatible=a;reboot", False),
                     ("dt_compatible=$(reboot)", False),
                     ("rootfs_size=1", False),
                     ("codename=A\"B", False)):
        p = subprocess.run([shell, GEN, "v", f, f], capture_output=True,
                           text=True, check=False,
                           env=dict(os.environ, SWU_META=meta))
        check("mk-sw-description.sh: SWU_META %r %s" % (meta, "taken" if ok
                                                         else "refused"),
              (p.returncode == 0) == ok and (not ok or meta in p.stdout),
              p.stdout + p.stderr)
    # a zip with a hand-made image.meta: refused, nothing converted
    zd = os.path.join(tmp, "badzip")
    os.makedirs(zd)
    shutil.copy(roots["ad5x"], os.path.join(zd, "rootfs.squashfs"))
    with open(os.path.join(zd, "image.meta"), "w") as fh:
        fh.write("codename=$(reboot)\n")
    subprocess.run("sha256sum rootfs.squashfs image.meta > SHA256SUMS && "
                   "zip -q -0 ../bad.zip rootfs.squashfs image.meta SHA256SUMS",
                   shell=True, cwd=zd, check=True)
    p = subprocess.run([shell, ZIP2SWU, os.path.join(tmp, "bad.zip"),
                        os.path.join(tmp, "bad.swu")],
                       env=dict(os.environ, AD5X_RECOVERY_LIB=lib,
                                AD5X_DATA=data),
                       capture_output=True, text=True, check=False)
    check("ad5x-zip-to-swu: a zip whose image.meta has shell in it refused",
          p.returncode != 0 and "FAILED" in p.stdout, p.stdout + p.stderr)


def main():
    shell = "/bin/sh"
    if sys.argv[1:2] == ["--shell"] and len(sys.argv) > 2:
        shell = os.path.abspath(sys.argv[2])
    if os.geteuid() == 0:
        print("test_image_compat: not as root")
        return 2
    tmp = tempfile.mkdtemp(prefix="kiln-image-compat-")
    try:
        test_rule(shell, tmp)
        test_printer_sh(shell, tmp)
        test_slot_b(shell, tmp)
        test_make_swu(shell, tmp)
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
