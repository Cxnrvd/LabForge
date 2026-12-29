"""Photograph a VMware lab that runs in the GitHub test, for its page in docs/guide/labs.

Windows desktops over Remote Desktop, the lab's web pages in a browser and real terminals on the Linux
machines. Like a record, a picture never decides whether a lab passes. No passwords in the pictures.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from windows_guest import KALI, kali, sh

OUT = Path("lab-screens")
SPLUNK = "http://127.0.0.1:8000/en-US"
SYSMON = "index=* source=*Sysmon*"
EVENTS = "eventvwr /c:Microsoft-Windows-Sysmon/Operational"

# The office computers of the first two cannot run on GitHub, and the domain controller alone says too
# little. The third has the pictures of its own console.
WITHOUT_DESKTOPS = ("red-team-range", "basic-ad", "dfir-lab")

# Windows: what to open next to the desktop itself. Linux: what to type.
PROGRAMS = {
    "DC01": [("users", "dsa.msc")], "lab-dc": [("sysmon", EVENTS)], "IIS01": [("iis", "inetmgr")],
    "CA01": [("authority", "certsrv.msc")], "MSSQL01": [("services", "services.msc")],
}
BLOCKED = "sudo journalctl -k | grep fw-drop | grep -oE '(SRC|DST|DPT)=[^ ]+' | paste - - - | tail -n 5"
TYPED = {
    "red-team-range": {"kali": ["nmap -Pn -n --open -p 22,80,445,3306,3389,8080 fw01"], "fw01": ["sudo nft list chain ip labforge_edge passing", BLOCKED],
                       "web01": ["systemctl --no-pager --type=service --state=running | grep -iE 'tomcat|shop|ssh'", "ss -lnt"],
                       "db01": ["systemctl status mysql --no-pager | head -n 9", "ss -lnt"]},
    "telecom-ad-rts": {"kali": ["nmap -Pn -n --open -p 25,53,80,143,445,1433,3389 fw01 DNS01"], "fw01": ["sudo nft list chain ip labforge_edge passing"],
                       "DNS01": ["systemctl status named --no-pager | head -n 9", "ss -lnt"], "MAIL01": ["ss -lnt", "systemctl --no-pager --type=service --state=running | grep -iE 'postfix|dovecot'"]},
    "identity-compromise-help-desk": {"operator": ["nmap -Pn -n --open -p 22,80,445,3389,8080 idp lab-dc"]},
    "edge-breach-to-ransom": {"affiliate": ["nmap -Pn -n --open -p 22,445,3389 vpn-edge lab-dc files"], "files": ["systemctl status smbd --no-pager | head -n 9", "ls -l /srv"]},
    "qilin-affiliate-replay": {"affiliate": ["nmap -Pn -n --open -p 22,445,3389 vpn-edge lab-dc files"], "files": ["systemctl status smbd --no-pager | head -n 9", "ls -l /srv"]},
    "basic-ad": {"kali": ["nmap -Pn -n --open -p 53,88,135,389,445,3389,5985 DC01"]},
    "wifi-lab": {"ap-target": ["systemctl --no-pager --type=service --state=running | grep -iE 'hostapd|dnsmasq|portal|wazuh'"],
                 "radius": ["systemctl status freeradius --no-pager | head -n 9"]},
    "the-beacon": {"victim": ["hostnamectl | head -n 8", "systemctl list-timers --no-pager | head -n 8", "ip -br addr"]},
}


def pages(slug: str, nodes: dict) -> list[dict]:
    if slug == "red-team-range":
        return [{"name": "web-shop", "url": f"http://{nodes['fw01'].ip}/showcase/index.action"}]
    if slug == "telecom-ad-rts":
        return [{"name": "portal", "url": f"http://{nodes['fw01'].ip}/customer.aspx"}]
    if slug == "identity-compromise-help-desk":
        base = f"http://{nodes['idp'].ip}:8080"
        login = {"url": f"{base}/admin/master/console/", "user": "admin", "password": nodes["idp"].credentials.password}
        return [{"name": "staff-portal", "url": f"{base}/realms/labforge/account"},
                {"name": "keycloak-users", "url": f"{base}/admin/master/console/#/labforge/users", "login": login}]
    if slug == "wifi-lab":
        return [{"name": "guest-portal", "url": f"http://{nodes['ap-target'].ip}/"}]
    if slug == "dfir-lab":
        login = {"url": f"{SPLUNK}/account/login", "user": "admin", "password": nodes["splunk01"].credentials.password}
        def search(q: str) -> str:
            return f"{SPLUNK}/app/search/search?q=search%20{q.replace(' ', '%20').replace('|', '%7C').replace('=', '%3D')}&earliest=-24h&latest=now"
        return [{"name": "splunk-sysmon", "url": search(SYSMON), "login": login, "wait": 20000},
                {"name": "splunk-by-event", "url": search(f"{SYSMON} | stats count by EventCode"), "login": login, "wait": 20000}]
    return []


def finance_share(nodes: dict, *, note: bool) -> list[tuple[str, str]]:
    """What to open on the domain controller of edge-breach-to-ransom to see the finance files."""
    files = nodes["files"]
    share = f"\\\\{files.ip}\\finance"
    opened = [("", f"cmd /c net use {share} {files.credentials.password} /user:{files.credentials.username}"), ("", f"explorer {share}")]
    return [*opened, ("ransom-note", f"notepad {share}\\README-RECOVER.txt")] if note else [*opened[:1], ("share-before", opened[1][1])]


def desktop(slug: str, host: str, ip: str, login: str, password: str, programs: list[tuple[str, str]] | None = None) -> None:
    """Log in to a Windows machine over Remote Desktop and photograph what is on its screen.

    ``programs``: what to open there instead of the usual ones, side by side. One without a name is opened and
    not photographed."""
    show = {**os.environ, "DISPLAY": ":77"}

    def x(*argv: str) -> None:
        subprocess.run(argv, env=show, check=False, capture_output=True, timeout=60)

    def picture(name: str) -> None:
        x("import", "-window", "root", str(OUT / f"{slug}-{host.lower()}-{name}.png"))

    screen = subprocess.Popen(["Xvfb", ":77", "-screen", "0", "1440x860x24"], stderr=subprocess.DEVNULL)
    time.sleep(2)
    log = (OUT / f"{slug}-{host.lower()}-rdp.log").open("w")
    client = subprocess.Popen(["xfreerdp3", f"/v:{ip}", f"/u:{login}", f"/p:{password}", "/cert:ignore", "/size:1440x860", "/bpp:32", "-decorations",
                               "/timeout:60000"], env=show, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
    try:
        time.sleep(100)  # the first login makes a profile, and Server Manager needs a while to fill in
        x("xdotool", "mousemove", "1100", "700")
        picture("desktop")
        for name, program in programs or []:
            x("xdotool", "key", "super+r")
            time.sleep(4)
            x("xdotool", "key", "ctrl+a")
            x("xdotool", "type", "--delay", "60", program)
            x("xdotool", "key", "Return")
            time.sleep(20)
            if program.startswith(("explorer", "notepad")) and len(programs) > 2:
                x("xdotool", "key", "super+Left" if program.startswith("explorer") else "super+Right")
                time.sleep(4)
                x("xdotool", "key", "Escape")  # Windows offers another window for the other half
                time.sleep(2)
            picture(name) if name else None
        for name, program in [] if programs else PROGRAMS.get(host, []):
            x("xdotool", "key", "super+r")
            time.sleep(4)
            x("xdotool", "type", "--delay", "60", program)
            x("xdotool", "key", "Return")
            time.sleep(35)
            x("xdotool", "key", "super+Up")
            time.sleep(3)
            if program == "dsa.msc":
                for keys in (["type", "labforge"], ["key", "Right"], ["type", "Users"]):
                    x("xdotool", *keys)
                    time.sleep(4)
            picture(name)
        print(f"{host} desktop: Remote Desktop {'open' if client.poll() is None else f'ended with {client.returncode}'}", flush=True)
    finally:
        client.kill()
        screen.kill()
        log.close()


def tools(windows: bool) -> None:
    """Install what the pictures need. Safe to call twice."""
    OUT.mkdir(exist_ok=True)
    # Newer Ubuntu releases only have version 3 of the Remote Desktop program.
    # Freeing the disk of the runner removes Chrome.
    if not Path("/opt/google/chrome/chrome").exists():
        deb = "https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb"
        print(sh("bash", "-c", f"curl -fsSL --retry 3 -o /tmp/chrome.deb {deb} && sudo apt-get install -y -qq /tmp/chrome.deb").stderr[-400:])
    for names in (["ttyd", "xvfb", "xdotool", "imagemagick"], ["freerdp3-x11"] if windows else []):
        print(sh("sudo", "apt-get", "install", "-y", "-qq", *names).stderr[-400:]) if names else None


def before(slug: str, nodes: dict, windows: dict[str, str]) -> None:
    """The finance files before the attack."""
    if slug != "edge-breach-to-ransom":
        return
    try:
        tools(windows=True)
        who = nodes["lab-dc"].credentials
        desktop(slug, "lab-dc", windows["lab-dc"], who.username, who.password, finance_share(nodes, note=False))
    except Exception as why:
        print(f"pictures: {why!r}", flush=True)


def collect_domain(nodes: dict) -> None:
    """Read the domain with BloodHound's collector. A later job of the workflow draws the map."""
    who, dc = nodes["DC01"].credentials, nodes["DC01"].ip
    done = kali("(command -v bloodhound-ce-python || apt-get install -y bloodhound-ce-python || "
                "{ apt-get install -y python3-venv && python3 -m venv /opt/bh && /opt/bh/bin/pip install -q bloodhound-ce && "
                "ln -s /opt/bh/bin/bloodhound-ce-python /usr/local/bin/; }) >/dev/null 2>&1; rm -rf /tmp/bh; mkdir -p /tmp/bh; cd /tmp/bh; "
                f"bloodhound-ce-python -d labforge.local -u '{who.username}' -p '{who.password}' -ns {dc} -dc dc01.labforge.local "
                "--dns-tcp -c All --zip 2>&1 | tail -n 15; cp /tmp/bh/*.zip /tmp/domain.zip", timeout=900)
    print(done.stdout[-1200:], done.stderr[-600:], sh("docker", "cp", f"{KALI}:/tmp/domain.zip", str(OUT / "domain.zip")).stderr, flush=True)


def knock(nodes: dict) -> None:
    """Kali tries to reach the database server through the firewall, which drops and logs it."""
    firewall, target = nodes["fw01"].ip, nodes["db01"].ip
    for step in (["ip", "route", "add", f"{target}/32", "via", firewall],
                 ["nmap", "-Pn", "-n", "-sT", "--max-retries", "0", "-p", "22,445,3306,3389,8080", target],
                 ["ip", "route", "del", f"{target}/32"]):
        done = sh("docker", "exec", "--privileged", KALI, *step)
        print("knock:", done.stdout[-400:], done.stderr[-200:], flush=True)


def take(slug: str, nodes: dict, *, linux: dict, windows: dict[str, str], attacker: str = "") -> None:
    """``linux``: the LinuxGuest of each machine. ``windows``: the address of each Windows machine."""
    try:
        tools(windows=bool(windows))
        print(sh("npm", "install", "--no-audit", "--no-fund", cwd="scripts/e2e").stderr[-400:])
        if slug == "red-team-range":
            knock(nodes)
        jobs = pages(slug, nodes)
        for host, commands in TYPED.get(slug, {}).items():
            if host == attacker:
                argv = ["docker", "exec", "-it", "-e", f"PS1=\\u@{host}:\\w# ", KALI, "bash", "--norc"]
            else:
                argv = ["ssh", "-t", "-i", str(linux[host].key), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                        "-o", "LogLevel=ERROR", f"vagrant@{linux[host].ip}"]
            jobs.append({"kind": "terminal", "host": host, "name": host.lower(), "commands": commands, "argv": argv, "wait": 9})
        if slug == "wifi-lab":  # what Kali's radio hears. In this test it is a simulated one, on the first virtual machine.
            ap = linux["ap-target"]
            scan = "iw dev $(iw dev | awk '$1==\"Interface\"{print $2; exit}') scan | grep -E 'SSID|freq|signal|Group cipher|suites'"
            jobs.append({"kind": "terminal", "host": "air", "name": "air", "commands": [scan], "wait": 12, "argv": [
                "ssh", "-t", "-i", str(ap.key), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
                f"vagrant@{ap.ip}", "sudo ip netns exec station env PS1='# ' bash --norc"]})
        if "ENDPOINT01" in windows:  # its own user is logged in there, and Remote Desktop would log that one off
            jobs.append({"kind": "console", "host": "ENDPOINT01", "url": f"http://{windows['ENDPOINT01']}:8006/"})
        listed = OUT / "jobs.json"
        listed.write_text(json.dumps(jobs))
        done = sh("node", "scripts/ci/lab_screens.js", slug, str(OUT), str(listed), timeout=1200)
        listed.unlink()
        print(done.stdout[-4000:], done.stderr[-1500:], flush=True)
        for host, ip in windows.items() if slug not in WITHOUT_DESKTOPS else []:
            who = nodes[host].credentials
            login = "Administrator" if slug == "telecom-ad-rts" else who.username
            desktop(slug, host, ip, login, who.password, finance_share(nodes, note=True) if slug == "edge-breach-to-ransom" else None)
        if slug == "telecom-ad-rts":
            collect_domain(nodes)
    except Exception as why:  # a missing picture is worth a line, not a failed lab
        print(f"pictures: {why!r}", flush=True)
