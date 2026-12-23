#!/usr/bin/env bash
# Example post_rollback_hook for snapper-rollback.
#
# Configure in /etc/snapper-rollback.conf:
#   post_rollback_hook = /etc/snapper-rollback-post.sh
#
# The hook receives the restored root path inside the btrfs top-level mount as
# its first argument.
#
# This example assumes /boot is inside the root subvolume. It mounts the
# restored root and the ESP listed as /boot/efi in its /etc/fstab, then runs
# mkinitcpio and grub-mkconfig inside a chroot.
set -euo pipefail

NEW_ROOT_PATH="${1:?restored root path is required}"

if [ ! -d "$NEW_ROOT_PATH" ]; then
    echo "error: restored root '$NEW_ROOT_PATH' does not exist" >&2
    exit 1
fi

MOUNTPOINT=$(findmnt -no TARGET -T "$NEW_ROOT_PATH")
DEV=$(findmnt -no SOURCE -T "$NEW_ROOT_PATH" | sed 's/\[.*\]$//')
SUBVOL_MAIN="${NEW_ROOT_PATH#"$MOUNTPOINT"/}"

# Unmount the top-level mount used by snapper-rollback, then mount the restored
# root subvolume as a proper root mount point for chroot.
if mountpoint -q "$MOUNTPOINT"; then
    umount "$MOUNTPOINT"
fi

WORKDIR=$(mktemp -d -p /run snapper-rollback.XXXXXX)
cleanup() {
    set +e
    umount "$WORKDIR/boot/efi" 2>/dev/null
    umount "$WORKDIR/sys" 2>/dev/null
    umount "$WORKDIR/proc" 2>/dev/null
    umount "$WORKDIR/dev" 2>/dev/null
    umount "$WORKDIR" 2>/dev/null
    rmdir "$WORKDIR" 2>/dev/null
}
trap cleanup EXIT

mount -o "subvol=$SUBVOL_MAIN" "$DEV" "$WORKDIR"

# Mount the ESP from the restored system's fstab if one is configured.
ESP_SPEC=$(awk '$2 == "/boot/efi" && $3 == "vfat" {print $1; exit}' \
    "$WORKDIR/etc/fstab")
if [ -n "$ESP_SPEC" ]; then
    case "$ESP_SPEC" in
        UUID=*) ESP_DEV="/dev/disk/by-uuid/${ESP_SPEC#UUID=}" ;;
        PARTUUID=*) ESP_DEV="/dev/disk/by-partuuid/${ESP_SPEC#PARTUUID=}" ;;
        LABEL=*) ESP_DEV="/dev/disk/by-label/${ESP_SPEC#LABEL=}" ;;
        /*) ESP_DEV="$ESP_SPEC" ;;
        *) ESP_DEV="" ;;
    esac
    if [ -n "$ESP_DEV" ] && [ -e "$ESP_DEV" ]; then
        mkdir -p "$WORKDIR/boot/efi"
        mount "$ESP_DEV" "$WORKDIR/boot/efi"
    else
        echo "warning: could not resolve ESP device from '$ESP_SPEC'" >&2
    fi
fi

if ! grep -qE '[[:space:]]/\.snapshots([[:space:]]|$)' "$WORKDIR/etc/fstab"; then
    echo "warning: $WORKDIR/etc/fstab has no /.snapshots mount entry" >&2
fi

mount --bind /dev "$WORKDIR/dev"
mount --bind /proc "$WORKDIR/proc"
mount --bind /sys "$WORKDIR/sys"

chroot "$WORKDIR" /bin/sh -c 'mkinitcpio -P && grub-mkconfig -o /boot/grub/grub.cfg'
