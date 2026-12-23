#!/bin/sh
# Start MariaDB, install WordPress on first start, then run Apache in the foreground.
set -eu
mkdir -p /run/mysqld && chown mysql:mysql /run/mysqld
mysqld_safe --skip-networking=0 --bind-address=127.0.0.1 >/var/log/mysqld.log 2>&1 &
i=0
until mysqladmin ping --silent 2>/dev/null; do
    i=$((i + 1)); [ "$i" -gt 60 ] && { echo "MariaDB did not start" >&2; exit 1; }
    sleep 1
done
mysql -uroot <<SQL
CREATE DATABASE IF NOT EXISTS wordpress;
CREATE USER IF NOT EXISTS 'wordpress'@'localhost' IDENTIFIED BY 'wordpress';
GRANT ALL ON wordpress.* TO 'wordpress'@'localhost';
FLUSH PRIVILEGES;
SQL
cd /var/www/html
WP="wp --allow-root --path=/var/www/html"
if [ ! -f wp-config.php ]; then
    $WP config create --dbname=wordpress --dbuser=wordpress --dbpass=wordpress --dbhost=127.0.0.1 --skip-check
fi
if ! $WP core is-installed 2>/dev/null; then
    $WP core install --url="$WP_URL" --title="$WP_TITLE" --admin_user="$WP_ADMIN_USER" \
        --admin_password="$WP_ADMIN_PASS" --admin_email="$WP_ADMIN_EMAIL" --skip-email
    for plugin in ${WP_ACTIVE_PLUGINS:-}; do
        $WP plugin activate "$plugin" || echo "could not activate $plugin" >&2
    done
fi
# Ownership is baked into the image (Dockerfile RUN chown -R). On WSL2 overlays a
# recursive chown of /var/www/html takes 10+ minutes and blocks Apache from starting,
# so the only fixups the entrypoint does are on the two directories WordPress wrote
# to just now: wp-config.php and the fresh install under wp-content.
chown www-data:www-data wp-config.php 2>/dev/null || true
if [ -d wp-content/uploads ]; then
    chown -R www-data:www-data wp-content/uploads
fi
exec apache2-foreground
