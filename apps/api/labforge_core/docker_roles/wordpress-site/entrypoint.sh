#!/bin/bash
# WordPress, installed and filled on the first start. The files of the clean site are kept in
# /var/backups/site-clean.tar.gz, and its database in /var/backups/site-clean.xml.
set -euo pipefail

start_wazuh_agent() {
    [ -n "${WAZUH_MANAGER_IP:-}" ] || return 0
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf
    # Once only: this script also runs when the machine is started again, and a second copy of these
    # settings would make the agent read every line twice.
    if ! grep -q 'Settings of this lab' /var/ossec/etc/ossec.conf; then
        cat >> /var/ossec/etc/ossec.conf <<'CONF'

<!-- Settings of this lab -->
<ossec_config>
  <syscheck>
    <directories realtime="yes" check_all="yes" report_changes="yes">/var/www/html</directories>
    <ignore>/var/www/html/wp-content/uploads</ignore>
    <directories realtime="yes" check_all="yes">/tmp,/var/tmp,/etc/cron.d,/var/spool/cron</directories>
  </syscheck>
  <localfile>
    <log_format>apache</log_format>
    <location>/var/log/apache2/access.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
  <localfile>
    <log_format>apache</log_format>
    <location>/var/log/apache2/error.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
</ossec_config>
CONF
    fi
    for _ in $(seq 1 30); do
        if /var/ossec/bin/agent-auth -m "$WAZUH_MANAGER_IP"; then break; fi
        sleep 2
    done
    /var/ossec/bin/wazuh-control start
    # Only a file that the first scan has seen can be reported as changed.
    for _ in $(seq 1 60); do
        if grep -q 'File integrity monitoring scan ended' /var/ossec/logs/ossec.log; then break; fi
        sleep 1
    done
}

# The address is the one the visitor typed, because LabForge may publish the site on another port.
export WORDPRESS_CONFIG_EXTRA='
$lab_host = $_SERVER["HTTP_HOST"] ?? "localhost";
define("WP_HOME", "http://" . $lab_host);
define("WP_SITEURL", "http://" . $lab_host);
define("AUTOMATIC_UPDATER_DISABLED", true);
define("WP_HTTP_BLOCK_EXTERNAL", true);
'
site() { su -s /bin/bash www-data -c 'cd /var/www/html && exec wp "$@"' -- wp "$@"; }

first_start() {
    until [ -f /var/www/html/wp-config.php ]; do sleep 1; done
    until php -r '
        mysqli_report(MYSQLI_REPORT_OFF);
        $c = @new mysqli(getenv("WORDPRESS_DB_HOST"), getenv("WORDPRESS_DB_USER"), getenv("WORDPRESS_DB_PASSWORD"));
        if ($c->connect_errno) exit(1);
        exit($c->query("CREATE DATABASE IF NOT EXISTS wordpress") ? 0 : 1);'; do sleep 2; done
    if ! site core is-installed 2>/dev/null; then
        site core install --url=http://localhost --title='Corner Bakery' --admin_user="$LABFORGE_USER" \
            --admin_password="$LABFORGE_PASSWORD" --admin_email=owner@bakery.example --skip-email
        # The theme that WordPress starts with shows a page about an architect.
        site theme activate twentytwentythree
        grep -rlF 'Mindblown: a blog about philosophy' /var/www/html/wp-content/themes/twentytwentythree |
            xargs -r sed -i 's/Mindblown: a blog about philosophy/Fresh bread every morning/'
        site post delete 1 2 --force
        site user create helen helen@bakery.example --role=editor --user_pass='Cinnamon-Roll-7' --display_name='Helen'
        site post create --post_status=publish --post_title='New opening hours' \
            --post_content='From Monday we open at six in the morning. Fresh bread is ready at half past six.'
        site post create --post_status=publish --post_title='Rye bread is back' \
            --post_content='Many of you asked, so here it is again. Every Tuesday and Friday, as long as it lasts.'
        site post create --post_status=publish --post_title='We are looking for help' \
            --post_content='Two mornings a week, behind the counter. Come by and ask for Helen.'
    fi
    if [ ! -f /var/backups/site-clean.tar.gz ]; then
        tar -C /var/www -czf /var/backups/site-clean.tar.gz html
        site export --stdout > /var/backups/site-clean.xml
    fi
    # Only now, so that the installation itself does not fill Wazuh with changes.
    start_wazuh_agent
    touch /var/lib/labforge-ready
}

rm -f /var/lib/labforge-ready /var/run/apache2/apache2.pid
first_start &
exec docker-entrypoint.sh apache2-foreground
