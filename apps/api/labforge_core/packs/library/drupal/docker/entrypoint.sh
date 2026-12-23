#!/bin/sh
# Install Drupal on first start with drush, pull every contrib module listed in
# DRUPAL_MODULES, then run Apache in the foreground. Subsequent restarts skip the
# install step because the SQLite file already exists.
set -eu

# The official drupal image uses composer-project layout: /opt/drupal is the project
# root (where composer.json lives), /opt/drupal/web is the web root. Apache's DocumentRoot
# points at /opt/drupal/web. drush runs from the project root and gets --uri/--root for the
# site; sites/ lives under the web root, not the project root.
PROJECT=/opt/drupal
WEB=/opt/drupal/web
cd "$PROJECT"
DB="$WEB/sites/default/private/drupal.sqlite"
mkdir -p "$(dirname "$DB")"

if [ ! -f "$DB" ]; then
    # Drupal needs settings.php to be writable before site-install. Both files live under
    # the web root in the composer-project layout.
    cp -n "$WEB/sites/default/default.settings.php" "$WEB/sites/default/settings.php"
    chown www-data:www-data "$WEB/sites/default/settings.php"
    chmod 666 "$WEB/sites/default/settings.php"

    # Drupal's db-url parser wants driver://host/database. For SQLite, use the
    # pseudo-host `localhost` and a double slash before the absolute path.
    drush --root="$WEB" \
        --db-url="sqlite://localhost/$DB" \
        site:install standard \
        --account-name="$DRUPAL_ADMIN_USER" \
        --account-pass="$DRUPAL_ADMIN_PASS" \
        --account-mail="$DRUPAL_ADMIN_MAIL" \
        --site-name="$DRUPAL_SITE_NAME" \
        --yes

    # drush rewrites settings.php during site-install; tighten it back down.
    chmod 444 "$WEB/sites/default/settings.php"

    for module in ${DRUPAL_MODULES:-}; do
        composer require "drupal/$module" --working-dir="$PROJECT" --no-interaction || \
            echo "could not fetch $module" >&2
        drush --root="$WEB" pm:enable "$module" --yes || \
            echo "could not enable $module" >&2
    done

    chown -R www-data:www-data "$WEB/sites/default"
fi

exec apache2-foreground
