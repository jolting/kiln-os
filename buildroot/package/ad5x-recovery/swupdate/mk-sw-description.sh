#!/bin/sh
# Print the sw-description for an AD5X main-OS update (shared by
# tools/make_swu.sh on the laptop and ad5x-zip-to-swu on the recovery OS).
#
# usage: [SWU_META="KEY=VALUE..."] mk-sw-description.sh VERSION ROOTFS SCRIPT [KERNEL]
#   ROOTFS  rootfs.squashfs, SCRIPT ad5x-slot-b.sh, KERNEL kernel.uimage
#   SWU_META  the root's boards and codename for the script's data:
#           dt_compatible=, dt_known=, codename= (ad5x-slot-b.sh); other
#           keys or characters are refused (the data reaches a shell)
# Every artifact gets its sha256; the script's data carries the sizes and
# sha256s it verifies after writing (docs/recovery-os.md).
set -e
VERSION=$1 ROOTFS=$2 SCRIPT=$3 KERNEL=$4
sha() { sha256sum "$1" | cut -d' ' -f1; }
size() { wc -c < "$1" | tr -d ' '; }
RSIZE=$(size "$ROOTFS") RSHA=$(sha "$ROOTFS") SSHA=$(sha "$SCRIPT")
DATA="rootfs_size=$RSIZE rootfs_sha256=$RSHA"
for kv in ${SWU_META:-}; do
	case "$kv" in
	dt_compatible=*|dt_known=*|codename=*) ;;
	*) echo "mk-sw-description: $kv: not dt_compatible=, dt_known= or codename=" >&2; exit 1 ;;
	esac
	case "${kv#*=}" in
	*[!A-Za-z0-9,._+:-]*) echo "mk-sw-description: $kv: characters outside A-Za-z0-9,._+:-" >&2; exit 1 ;;
	esac
	DATA="$DATA $kv"
done
KIMG=
if [ -n "$KERNEL" ]; then
	KSIZE=$(size "$KERNEL") KSHA=$(sha "$KERNEL")
	DATA="$DATA kernel_size=$KSIZE kernel_sha256=$KSHA"
	KIMG="		{
			filename = \"kernel.uimage\";
			device = \"/dev/disk/by-partlabel/kernel2\";
			type = \"raw\";
			sha256 = \"$KSHA\";
		},"
fi
cat <<DESC
software =
{
	version = "$VERSION";
	description = "Kiln OS (main system) for slot B";
	hardware-compatibility: [ "1.0" ];

	images: (
$KIMG
		{
			filename = "rootfs.squashfs";
			device = "/dev/disk/by-partlabel/rootfs2";
			type = "raw";
			sha256 = "$RSHA";
		}
	);

	scripts: (
		{
			filename = "ad5x-slot-b.sh";
			type = "shellscript";
			data = "$DATA";
			sha256 = "$SSHA";
		}
	);
}
DESC
