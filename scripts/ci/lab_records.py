"""Save what a lab looks like from the inside, for its documentation: what every step of the exercise
printed, and read-only looks at the network, the services, the domain and the alerts.

Each record is one text file in ``lab-records/<slug>``: the machine, the command and what it printed.
A record never decides whether a lab passes. Everything in these labs is made up, logins included.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path("lab-records")
NMAP = "command -v nmap >/dev/null || apt-get install -y -qq nmap >/dev/null 2>&1; nmap -Pn -n -sV --version-light --open"

ON_LINUX = [
    ("network", "ip -br addr show | grep -v '^docker\\|^br-\\|^veth'; echo; ip route; echo; grep -v '^#\\|^$\\|::' /etc/hosts"),
    ("listening services", "ss -Htlnp | awk '{print $4, $6}' | sort -u"),
    ("firewall rules", "iptables -S 2>/dev/null; iptables -t nat -S 2>/dev/null | grep -v '^-P'; nft list ruleset 2>/dev/null | head -150"),
]

# One command each: the "&" between two ends up in the XML of a Windows task, which refuses it.
WINDOWS = {
    "network": "ipconfig /all",
    "routes": "route print -4",
    "listening services": "netstat -ano -p tcp | findstr LISTENING",
    "firewall state": "netsh advfirewall show allprofiles state",
    "domain controller it uses": "nltest /dsgetdc:labforge.local",
}


def domain_facts(dc: str, login: str, password: str) -> list[tuple[str, str]]:
    who = f"-d labforge.local -u '{login}' -p '{password}'"
    return [
        ("domain accounts", f"nxc ldap {dc} {who} --users"),
        ("domain groups", f"nxc ldap {dc} {who} --groups | grep -v 'membercount: 0'"),
        ("domain administrators", f"nxc ldap {dc} {who} --groups 'Domain Admins'"),
        ("password rules", f"nxc smb {dc} {who} --pass-pol"),
        ("shared folders", f"nxc smb {dc} {who} --shares"),
        ("accounts with a service name",
         f"nxc ldap {dc} {who} --query '(&(objectClass=user)(servicePrincipalName=*)(!(objectClass=computer)))' 'sAMAccountName servicePrincipalName'"),
        ("accounts without Kerberos preauthentication",
         f"nxc ldap {dc} {who} --query '(userAccountControl:1.2.840.113556.1.4.803:=4194304)' 'sAMAccountName userAccountControl'"),
    ]


ALERTS = r"""python3 - <<'PY'
import collections, json
seen, first = collections.Counter(), {}
for line in open('/var/ossec/logs/alerts/alerts.json', errors='replace'):
    try: a = json.loads(line)
    except ValueError: continue
    r = a['rule']
    if r['level'] < 5 or 'sca' in r.get('groups', []): continue
    key = (r['level'], r['id'], a['agent']['name'], r['description'])
    seen[key] += 1
    first.setdefault(key, (a['timestamp'][11:19], ','.join(r.get('mitre', {}).get('id', []))))
print(f"{'first':9}{'level':6}{'rule':8}{'machine':11}{'times':6}{'ATT&CK':22}description")
for key, n in sorted(seen.items(), key=lambda x: first[x[0]][0]):
    print(f"{first[key][0]:9}{key[0]:<6}{key[1]:8}{key[2]:11}{n:<6}{first[key][1]:22}{key[3][:110]}")
PY"""

WAZUH = [
    ("siem", "alerts by rule", ALERTS),
    ("siem", "own rules of the lab", "grep -l LabForge -r /var/ossec/etc/rules | xargs grep -L labforge_wifi | xargs cat"),
    ("siem", "agents", "/var/ossec/bin/agent_control -l"),
]

EXTRA: dict[str, list[tuple[str, str, str]]] = {
    "qilin-affiliate-replay": [
        ("affiliate", "ports the attacker sees", f"{NMAP} -p 22,80,88,135,139,389,443,445,1514,1515,3389,5985,55000 vpn-edge lab-dc files siem"),
        *WAZUH,
    ],
    "identity-compromise-help-desk": [
        ("operator", "ports the attacker sees", f"{NMAP} -p 22,80,88,135,139,389,443,445,1514,1515,3389,5985,8080,55000 idp lab-dc siem"),
        *WAZUH,
    ],
    "edge-breach-to-ransom": [
        ("affiliate", "ports the attacker sees", f"{NMAP} -p 22,80,88,135,139,389,443,445,1514,1515,3389,5985,55000 vpn-edge lab-dc files siem"),
        ("files", "finance share after the attack", "ls -l /srv/shares/finance; echo; cat /srv/shares/finance/README-RECOVER.txt; echo; testparm -s 2>/dev/null"),
        *WAZUH,
    ],
    "red-team-range": [
        ("kali", "ports on the published site", f"{NMAP} -p- --min-rate 2000 fw01"),
        ("fw01", "ports inside, seen from the firewall", "for t in 'web01 8080' 'web01 22' 'db01 3306' 'DC01 88' 'DC01 389' 'DC01 445'; do set -- $t; timeout 4 bash -c \"</dev/tcp/$1/$2\" 2>/dev/null && echo \"$t open\" || echo \"$t closed\"; done"),
        ("web01", "ports inside, seen from the web server", "for t in 'fw01 80' 'db01 3306' 'db01 22' 'DC01 88' 'DC01 389' 'DC01 445'; do set -- $t; timeout 4 bash -c \"</dev/tcp/$1/$2\" 2>/dev/null && echo \"$t open\" || echo \"$t closed\"; done"),
        ("web01", "the web shop", "ls -l /opt/tomcat/webapps/showcase/WEB-INF/lib/ | grep -i struts2-core; ps -eo user,args | grep -i [t]omcat | cut -c1-160"),
        ("web01", "what the shop's database login may do", "MYSQL_PWD=Shop-Reader-19 mysql -h db01 -u shop -t -e \"SHOW GRANTS; SHOW TABLES FROM shop\""),
        ("kali", "answer of the hole CVE-2017-5638", "curl -s -m 40 -o /dev/null -D - -H \"Content-Type: %{#context['com.opensymphony.xwork2.dispatcher.HttpServletResponse'].addHeader('X-Lab',40+2)}.multipart/form-data\" http://fw01/showcase/index.action"),
    ],
    "telecom-ad-rts": [
        ("kali", "ports the attacker sees", f"{NMAP} -p 22,25,53,80,88,135,143,389,443,445,587,636,993,1433,3268,3389,5985 fw01 DNS01 IIS01 MSSQL01 DC01 CA01 MAIL01"),
        ("kali", "portal answer to a normal search and to a quote",
         "curl -s -i -m 60 'http://fw01/customer.aspx?number=1001' | head -40; echo; echo ---; curl -s -i -m 60 -G --data-urlencode \"number='\" http://fw01/customer.aspx | head -40"),
        ("kali", "certificate templates with a weakness",
         "cd /tmp && certipy-ad find -u svc-billing@labforge.local -p Bill-Export-44 -dc-ip $(getent hosts DC01 | awk '{print $1; exit}') -vulnerable -stdout"),
        ("kali", "rights on the database server", "bash /tmp/portal-run.sh 'whoami /all'"),
        ("DNS01", "zone file", "cat /etc/bind/named.conf.local /etc/bind/*northtel* 2>/dev/null"),
    ],
}


class Records:
    def __init__(self, slug: str) -> None:
        self.folder, self.slug, self.count = ROOT / slug, slug, 0
        self.folder.mkdir(parents=True, exist_ok=True)

    def save(self, host: str, title: str, command: str, output: str) -> None:
        self.count += 1
        name = re.sub(r"[^a-z0-9]+", "-", f"{host} {title}".lower()).strip("-")[:70]
        (self.folder / f"{self.count:02}-{name}.txt").write_text(
            f"# {title}\n# on {host}\n$ {command}\n\n{output.strip()}\n", encoding="utf-8")

    def look(self, on, host: str, title: str, command: str, shown: str = "") -> None:
        try:
            done = on(host, command)
            self.save(host, title, shown or command, done.stdout + (done.stderr if not done.stdout.strip() else ""))
        except Exception as why:  # a missing record is worth a line, not a failed lab
            print(f"no record of {title} on {host}: {why}")

    def everything(self, on, *, linux: list[str], windows: dict[str, tuple[str, str]], dc: str, asks: str) -> None:
        """``windows``: the administrator login of each. ``asks``: the machine that can reach them with nxc."""
        for host in linux:
            for title, command in ON_LINUX:
                self.look(on, host, title, command)
        for host, (login, password) in windows.items():
            for title, command in WINDOWS.items():
                self.look(on, asks, f"{host} {title}",
                          f"timeout 200 nxc smb {host} -d labforge.local -u '{login}' -p '{password}' --dcom-timeout 30 -x '{command}'", command)
        if dc in windows:
            for title, command in domain_facts(dc, *windows[dc]):
                self.look(on, asks, title, f"timeout 200 {command}", command)
        for host, title, command in EXTRA.get(self.slug, []):
            self.look(on, host, title, command)
        print(f"saved {self.count} records in {self.folder}", flush=True)
