"""Readable titles for the packs generated from Vulhub.

Run with no arguments to rewrite the titles of the existing vulhub-* packs in place
(cd apps/api && .venv/bin/python ../../scripts/vulhub_titles.py). build_vulhub_library.py
uses nice_title() for new ones.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

LIBRARY = Path(__file__).resolve().parents[1] / "apps/api/labforge_core/packs/library"

PRODUCTS = {
    "1panel": "1Panel", "activemq": "Apache ActiveMQ", "adminer": "Adminer", "apache-cxf": "Apache CXF",
    "apache-druid": "Apache Druid", "appweb": "Embedthis Appweb", "bash": "GNU Bash", "coldfusion": "Adobe ColdFusion",
    "comfyui": "ComfyUI", "couchdb": "Apache CouchDB", "cups-browsed": "CUPS cups-browsed", "django": "Django",
    "drupal": "Drupal", "elasticsearch": "Elasticsearch", "elfinder": "elFinder", "erlang": "Erlang/OTP SSH",
    "fastjson": "Fastjson", "ffmpeg": "FFmpeg", "flink": "Apache Flink", "geoserver": "GeoServer",
    "ghostscript": "Ghostscript", "git": "Git", "gitlab": "GitLab", "glassfish": "GlassFish", "goahead": "GoAhead",
    "gogs": "Gogs", "gotenberg": "Gotenberg", "gradio": "Gradio", "grafana": "Grafana", "h2database": "H2 Database",
    "hertzbeat": "Apache HertzBeat", "hugegraph": "Apache HugeGraph", "imagemagick": "ImageMagick",
    "inetutils": "GNU inetutils telnetd", "influxdb": "InfluxDB", "jackson": "Jackson", "jboss": "JBoss",
    "jenkins": "Jenkins", "jetty": "Eclipse Jetty", "jmeter": "Apache JMeter", "kafka": "Apache Kafka",
    "langflow": "Langflow", "laravel": "Laravel", "librsvg": "librsvg", "libssh": "libssh", "liferay-portal": "Liferay Portal",
    "livewire": "Laravel Livewire", "log4j": "Apache Log4j", "metabase": "Metabase", "mini_httpd": "mini_httpd",
    "mysql": "MySQL", "n8n": "n8n", "nacos": "Alibaba Nacos", "neo4j": "Neo4j", "next.js": "Next.js", "nexus": "Sonatype Nexus",
    "nginx": "nginx", "nginx-ui": "Nginx UI", "ofbiz": "Apache OFBiz", "openclaw": "OpenClaw", "openfire": "Openfire",
    "opensmtpd": "OpenSMTPD", "openssl": "OpenSSL", "opentsdb": "OpenTSDB", "owncloud": "ownCloud", "pdfjs": "PDF.js",
    "pgadmin": "pgAdmin", "php": "PHP", "phpmailer": "PHPMailer", "phpunit": "PHPUnit", "polkit": "polkit",
    "postgres": "PostgreSQL", "python": "Python", "python-pil": "Python Pillow", "rails": "Ruby on Rails",
    "react": "React Server Components", "redis": "Redis", "rocketmq": "Apache RocketMQ", "ruby": "Ruby",
    "saltstack": "SaltStack", "samba": "Samba", "shiro": "Apache Shiro", "solr": "Apache Solr", "spring": "Spring",
    "struts2": "Apache Struts 2", "superset": "Apache Superset", "supervisor": "Supervisor", "teamcity": "JetBrains TeamCity",
    "tomcat": "Apache Tomcat", "uwsgi": "uWSGI", "vite": "Vite", "weblogic": "Oracle WebLogic", "webmin": "Webmin",
    "xstream": "XStream",
}

NICKNAMES = {
    "CVE-2021-44228": "Log4Shell", "CVE-2014-6271": "Shellshock", "CVE-2022-22965": "Spring4Shell",
    "CVE-2022-22963": "Spring Cloud Function RCE", "CVE-2017-5638": "Struts S2-045", "CVE-2014-0160": "Heartbleed",
    "CVE-2017-7494": "SambaCry", "CVE-2019-15107": "Webmin password_change RCE", "CVE-2021-41773": "path traversal",
    "CVE-2017-12615": "PUT upload RCE (Ghostcat family)", "CVE-2020-1938": "Ghostcat", "CVE-2022-0543": "Lua sandbox escape",
    "CVE-2024-23897": "arbitrary file read", "CVE-2023-46604": "OpenWire RCE", "CVE-2015-5254": "deserialization RCE",
    "CVE-2018-7600": "Drupalgeddon 2", "CVE-2018-7602": "Drupalgeddon 3", "CVE-2020-14882": "console auth bypass",
}


def display(slug: str) -> str:
    slug = slug.lower()
    if slug in PRODUCTS:
        return PRODUCTS[slug]
    for key in sorted(PRODUCTS, key=len, reverse=True):
        if slug.startswith(key):
            return PRODUCTS[key]
    return slug.replace("-", " ").replace("_", " ").title()


def nice_title(slug: str, label: str, cves: list[str], image: str | None) -> str:
    """e.g. 'Apache Log4j: Log4Shell (CVE-2021-44228)' or 'Apache ActiveMQ 5.11.1: CVE-2015-5254'."""
    name = display(slug)
    version = ""
    if image:
        repo = image.split("@")[0].rsplit("/", 1)[-1].split(":")[0].lower()
        if repo in PRODUCTS and repo != slug.lower() and not slug.lower().startswith(repo):
            name = f"{PRODUCTS[repo]} ({name})"
        tag = image.split("@")[0].rsplit(":", 1)[-1] if ":" in image.split("@")[0].rsplit("/", 1)[-1] else ""
        m = re.match(r"^\d+(?:\.\d+)*", tag)
        if m:
            version = f" {m.group(0)}"
    cve = cves[0] if cves else ""
    nick = NICKNAMES.get(cve, "")
    ident = label.upper() if label and "CVE-" not in label.upper() else cve
    if nick and ident and ident != cve and ident.lower() not in nick.lower():
        what = f"{nick} ({ident}, {cve})"
    elif nick:
        what = f"{nick} ({cve})"
    elif ident and cve and ident != cve:
        what = f"{ident} ({cve})"
    else:
        what = ident or cve
    return f"{name}{version}: {what}"


def main() -> int:
    changed = 0
    for pack in sorted(LIBRARY.glob("vulhub-*/pack.yaml")):
        data = yaml.safe_load(pack.read_text(encoding="utf-8"))
        notes = data.get("notes", "")
        m = re.search(r"From Vulhub \(([^/)]+)/([^)]+)\)", notes)
        if not m:
            continue
        image = (data.get("platforms", {}).get("docker") or {}).get("image")
        # The pinned image has no tag; the readable one is in the description/notes ("Image repo:tag pinned to ...").
        t = re.search(r"Image (\S+) pinned", notes)
        title = nice_title(m.group(1), m.group(2), data.get("cves", []), t.group(1) if t else image)
        if data.get("title") != title:
            text = pack.read_text(encoding="utf-8")
            old = yaml.safe_dump({"title": data["title"]}, allow_unicode=True).strip()
            new = yaml.safe_dump({"title": title}, allow_unicode=True, width=1000).strip()
            if old not in text:
                print("could not rewrite", pack.parent.name)
                continue
            pack.write_text(text.replace(old, new, 1), encoding="utf-8")
            changed += 1
    print(f"retitled {changed} packs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
