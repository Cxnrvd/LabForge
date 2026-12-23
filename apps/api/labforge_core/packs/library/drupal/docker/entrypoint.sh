#!/bin/sh
# Install Drupal on first start with drush, pull every contrib module listed in
# DRUPAL_MODULES, then run Apache in the foreground. Subsequent restarts skip the
# install step because the SQLite file already exists.
set -eu

cd /var/www/html
DB=/var/www/html/sites/default/private/drupal.sqlite

if [ ! -f "$DB" ]; then
    # Drupal needs settings.php to be writable before site-install.
    cp -n sites/default/default.settings.php sites/default/settings.php
    chown www-data:www-data sites/default/settings.php
    chmod 666 sites/default/settings.php

    drush --root=/var/www/html \
        --db-url="sqlite://$DB" \
        site:install standard \
        --account-name="$DRUPAL_ADMIN_USER" \
        --account-pass="$DRUPAL_ADMIN_PASS" \
        --account-mail="$DRUPAL_ADMIN_MAIL" \
        --site-name="$DRUPAL_SITE_NAME" \
        --yes

    # drush writes settings.php during site-install; tighten it back down.
    chmod 444 sites/default/settings.php

    for module in ${DRUPAL_MODULES:-}; do
        # composer require fetches a module release; drush enables it.
        composer require "drupal/$module" --working-dir=/var/www/html --no-interaction || \
            echo "could not fetch $module" >&2
        drush --root=/var/www/html pm:enable "$module" --yes || \
            echo "could not enable $module" >&2
    done

    chown -R www-data:www-data /var/www/html/sites/default
fi

exec apache2-foreground
