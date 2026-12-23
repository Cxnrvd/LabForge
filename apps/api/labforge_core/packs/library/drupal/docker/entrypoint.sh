#!/bin/sh
# On first start, rotate the baked-in placeholder admin password to the per-node one that
# arrives as DRUPAL_ADMIN_PASS. A sentinel under sites/default/private keeps subsequent
# restarts fast and keeps the password out of the image layer.
set -eu

SENTINEL=/opt/drupal/web/sites/default/private/.labforge-admin-rotated

if [ ! -f "$SENTINEL" ] && [ -n "${DRUPAL_ADMIN_PASS:-}" ]; then
    drush --root=/opt/drupal/web user:password \
        "${DRUPAL_ADMIN_USER:-admin}" "$DRUPAL_ADMIN_PASS"
    : >"$SENTINEL"
    chown www-data:www-data "$SENTINEL"
fi

exec apache2-foreground
