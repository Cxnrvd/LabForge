#!/bin/sh
# Seed configuration.php + the SQLite database on first start, insert the admin user,
# then unzip every extension into /var/www/html so the installer finds it on first visit.
# Subsequent restarts skip the seed because configuration.php already exists.
set -eu

cd /var/www/html

# The official joomla image's own docker-entrypoint copies /usr/src/joomla/. into
# /var/www/html only when the directory is empty; LabForge mounts a volume there and seeds
# configuration.php and extensions-seed/ into it, so the directory is NOT empty and the
# official entrypoint skips the copy. Seed the Joomla source ourselves if the core files
# aren't present yet, keeping anything LabForge already dropped in (configuration.php,
# data/, extensions-seed/).
if [ ! -f index.php ] && [ -d /usr/src/joomla ]; then
    # cp -an: archive + no-clobber. configuration.php and extensions-seed/ stay as-is.
    cp -an /usr/src/joomla/. /var/www/html/
    chown -R www-data:www-data /var/www/html
fi

DB=/var/www/html/data/joomla.sqlite

if [ ! -f configuration.php ]; then
    # The official image's installation/ wizard writes configuration.php on first web hit.
    # LabForge wants the admin account seeded without the wizard, so write a minimal config
    # here and unpack the installation database schema for SQLite.
    cat >configuration.php <<PHP
<?php
class JConfig {
    public \$dbtype = 'sqlite';
    public \$host = 'localhost';
    public \$user = '';
    public \$password = '';
    public \$db = '$DB';
    public \$dbprefix = 'jos_';
    public \$sitename = '${JOOMLA_SITE_NAME}';
    public \$mailfrom = '${JOOMLA_ADMIN_MAIL}';
    public \$fromname = '${JOOMLA_SITE_NAME}';
    public \$secret = 'LabForgeJoomlaSecret1234567890abcd';
    public \$tmp_path = '/var/www/html/tmp';
    public \$log_path = '/var/www/html/administrator/logs';
    public \$offline = '0';
    public \$debug = '0';
    public \$live_site = '';
    public \$offset = 'UTC';
}
PHP
    chown www-data:www-data configuration.php
    chmod 444 configuration.php

    # Run the installer SQL that ships in installation/sql/sqlite/base.sql to seed the DB.
    if [ -f installation/sql/sqlite/base.sql ]; then
        sqlite3 "$DB" < installation/sql/sqlite/base.sql || echo "base schema already applied" >&2
    fi

    # Admin user. #__users password is bcrypt in Joomla 4; we insert the row with an openssl
    # bcrypt hash computed at container start so each lab gets its own password.
    HASH=$(php -r "echo password_hash(getenv('JOOMLA_ADMIN_PASS'), PASSWORD_BCRYPT);")
    sqlite3 "$DB" <<SQL
INSERT OR REPLACE INTO jos_users (name, username, email, password, block, registerDate)
VALUES ('${JOOMLA_ADMIN_USER}', '${JOOMLA_ADMIN_USER}', '${JOOMLA_ADMIN_MAIL}', '${HASH}', 0, datetime('now'));
SQL

    # Unpack every seeded extension zip into /var/www/html so Joomla's discover-install sees it.
    if [ -d extensions-seed ]; then
        for zip in extensions-seed/*.zip; do
            [ -f "$zip" ] || continue
            dest="/var/www/html/tmp/$(basename "$zip" .zip)"
            mkdir -p "$dest"
            unzip -q -o "$zip" -d "$dest" || echo "could not unzip $zip" >&2
        done
    fi

    chown -R www-data:www-data /var/www/html/data /var/www/html/tmp
fi

exec apache2-foreground
