#!/bin/bash
# Provisions the domain on first start, then runs the domain controller in the foreground.
set -euo pipefail

REALM="${LF_REALM:-LAB.LOCAL}"
DOMAIN="${REALM%%.*}"
PASSWORD="${LF_ADMIN_PASSWORD:-}"

if [ -z "$PASSWORD" ]; then
    echo "LF_ADMIN_PASSWORD is not set" >&2
    exit 1
fi

MARK=/var/lib/samba/.lf-provisioned
if [ ! -f "$MARK" ]; then
    # A failed earlier try can leave half a domain behind.
    rm -rf /var/lib/samba/private/* /var/lib/samba/sysvol/* /etc/samba/smb.conf
    # posix:eadb keeps the file ACLs in a database file, because a container's filesystem often cannot
    # store the extended attributes provisioning wants to write.
    samba-tool domain provision \
        --use-rfc2307 --realm="$REALM" --domain="$DOMAIN" --server-role=dc \
        --dns-backend=SAMBA_INTERNAL --adminpass="$PASSWORD" \
        --option="dns forwarder=127.0.0.11" --option="posix:eadb=/var/lib/samba/eadb.tdb" \
        --option="server schannel=auto"
    cp /var/lib/samba/private/krb5.conf /etc/krb5.conf
    touch "$MARK"
fi

exec samba -i -M single
