"""Adds a version check to the best-known Vulhub packs.

Each check runs inside the container and reads the version of the vulnerable component (a jar name,
a binary's own version output), so Prove it shows the pinned release is the vulnerable one, not just
that something is listening. Nothing here sends an exploit. Safe to re-run.

    cd apps/api && .venv/bin/python ../../scripts/vulhub_checks.py
"""
from __future__ import annotations

from pathlib import Path

import yaml

LIBRARY = Path(__file__).resolve().parents[1] / "apps/api/labforge_core/packs/library"

JAR = "find / -xdev -name '{}' 2>/dev/null | head -1"

CHECKS: dict[str, tuple[str, str, str]] = {
    # pack id: (check name, command, regex the output must match)
    "vulhub-log4j-cve-2021-44228": ("Log4j 2.14.1 core library is present", JAR.format("log4j-core*.jar"), r"log4j-core-2\.14\.1\.jar"),
    "vulhub-struts2-s2-045": ("Struts 2.3.30 core library is present", JAR.format("struts2-core*.jar"), r"struts2-core-2\.3\.30\.jar"),
    "vulhub-bash-cve-2014-6271": ("Bash is the 4.3 release", "bash --version | head -1", r"version 4\.3"),
    "vulhub-redis-cve-2022-0543": ("Redis is 5.0.7", "redis-server --version", r"v=5\.0\.7"),
    "vulhub-activemq-cve-2015-5254": ("ActiveMQ broker is 5.11.1", JAR.format("activemq-broker*.jar"), r"activemq-broker-5\.11\.1\.jar"),
    "vulhub-activemq-cve-2023-46604": ("ActiveMQ broker is 5.17.3", JAR.format("activemq-broker*.jar"), r"activemq-broker-5\.17\.3\.jar"),
    "vulhub-jenkins-cve-2024-23897": ("Jenkins is 2.441", "java -jar /usr/share/jenkins/jenkins.war --version 2>&1 | head -1", r"^2\.441$"),
    "vulhub-drupal-cve-2018-7600": ("Drupal core is 8.5.0", "grep 'const VERSION' /var/www/html/core/lib/Drupal.php", r"8\.5\.0"),
    "vulhub-samba-cve-2017-7494": ("Samba is 4.6.3", "smbd -V", r"4\.6\.3"),
    "vulhub-elasticsearch-cve-2015-1427": ("Elasticsearch is 1.4.2", JAR.format("elasticsearch-*.jar"), r"elasticsearch-1\.4\.2\.jar"),
    "vulhub-nginx-cve-2017-7529": ("nginx is 1.13.2", "nginx -v 2>&1", r"nginx/1\.13\.2"),
    "vulhub-grafana-cve-2021-43798": ("Grafana is 8.2.6", "grafana-server -v 2>&1 | head -1", r"Version 8\.2\.6"),
    "vulhub-webmin-cve-2019-15107": ("Webmin is 1.910", "cat /usr/share/webmin/version", r"^1\.910"),
    "vulhub-php-cve-2012-1823": ("PHP is 5.4.1", "php -v 2>&1 | head -1", r"PHP 5\.4\.1 "),
    "vulhub-solr-cve-2019-0193": ("Solr core is 8.1.1", JAR.format("solr-core*.jar"), r"solr-core-8\.1\.1\.jar"),
    "vulhub-openssl-cve-2014-0160": ("OpenSSL is 1.0.1c", "openssl version 2>&1", r"OpenSSL 1\.0\.1c"),
    "vulhub-fastjson-1.2.24-rce": ("The Fastjson demo application is present", JAR.format("fastjsondemo.jar"), r"fastjsondemo\.jar"),
}

OLD_NOTE = "The check only proves the service is listening; read the Vulhub page for the request that shows the flaw."
NEW_NOTE = ("The checks read the vulnerable version inside the container and that the port is listening; "
            "read the Vulhub page for the request that shows the flaw.")


def main() -> int:
    changed = 0
    for pack_id, (name, command, regex) in CHECKS.items():
        path = LIBRARY / pack_id / "pack.yaml"
        if not path.exists():
            print("missing", pack_id)
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        verify = [v for v in data.get("verify", []) if v.get("type") != "command" or v.get("name") != name]
        verify.append({"type": "command", "name": name, "command": command, "expect_regex": regex})
        data["verify"] = verify
        data["notes"] = str(data.get("notes", "")).replace(OLD_NOTE, NEW_NOTE)
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        changed += 1
    print(f"added a version check to {changed} packs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
