#!/usr/bin/env bash
# Prep a Vagrant box from an OVA/OVF you already own.
#
# Use this to make pfSense CE and OPNsense usable as real VMs in LabForge: pfSense has no
# published Vagrant box and the community ones for OPNsense are stale, but anyone can
# export their own OVA from an installed VirtualBox VM or download the vendor's OVA. This
# script imports the OVA into VirtualBox, bundles it as a .box, and registers it with
# Vagrant under a name you pick.
#
# Usage:
#   scripts/prep-ova-box.sh /path/to/pfsense.ova labforge/pfsense
#   scripts/prep-ova-box.sh /path/to/opnsense.ova labforge/opnsense
#
# Then point LabForge at it:
#   export LABFORGE_PFSENSE_BOX=labforge/pfsense
#   export LABFORGE_OPNSENSE_BOX=labforge/opnsense
#
# The first Build of a lab that lists an OsType.PFSENSE_2_7 or OPNSENSE_24 node will pick
# up that box instead of the Ubuntu fallback.

set -euo pipefail

if [ "$#" -lt 2 ]; then
    echo "usage: $(basename "$0") <path-to-ova> <box-name>" >&2
    exit 2
fi

OVA_PATH="$1"
BOX_NAME="$2"

if [ ! -f "$OVA_PATH" ]; then
    echo "OVA file not found: $OVA_PATH" >&2
    exit 1
fi

if ! command -v VBoxManage >/dev/null 2>&1; then
    echo "VBoxManage is not on PATH. Install VirtualBox and retry." >&2
    exit 1
fi

if ! command -v vagrant >/dev/null 2>&1; then
    echo "vagrant is not on PATH. Install Vagrant and retry." >&2
    exit 1
fi

WORKDIR="$(mktemp -d -t labforge-ova.XXXXXX)"
trap 'rm -rf "$WORKDIR"' EXIT

VM_NAME="labforge-ova-$RANDOM"
echo "[prep] importing $OVA_PATH into VirtualBox as $VM_NAME"
VBoxManage import "$OVA_PATH" --vsys 0 --vmname "$VM_NAME" >/dev/null

BOX_FILE="$WORKDIR/box.box"
echo "[prep] packaging $VM_NAME into $BOX_FILE"
vagrant package --base "$VM_NAME" --output "$BOX_FILE" >/dev/null

echo "[prep] registering as $BOX_NAME"
vagrant box add --force "$BOX_NAME" "$BOX_FILE"

echo "[prep] removing temporary VM $VM_NAME"
VBoxManage unregistervm "$VM_NAME" --delete >/dev/null 2>&1 || true

echo "[prep] done. Point LabForge at it:"
case "$BOX_NAME" in
    *pfsense*) echo "    export LABFORGE_PFSENSE_BOX=$BOX_NAME";;
    *opnsense*) echo "    export LABFORGE_OPNSENSE_BOX=$BOX_NAME";;
    *) echo "    (set the right LABFORGE_*_BOX env for this box)";;
esac
