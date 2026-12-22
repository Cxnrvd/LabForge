"""An nmap scan becomes machines with the packs that rebuild what it saw."""

from __future__ import annotations

from labforge_core.services import importers, scan_match


def _xml(*hosts: str) -> str:
    return f'<?xml version="1.0"?><nmaprun>{"".join(hosts)}</nmaprun>'


def _host(ip: str, *ports: str, name: str = "") -> str:
    hn = f'<hostnames><hostname name="{name}"/></hostnames>' if name else ""
    return f'<host><address addr="{ip}" addrtype="ipv4"/>{hn}<ports>{"".join(ports)}</ports></host>'


def _port(n: int, name: str, product: str = "", version: str = "", cpe: str = "") -> str:
    c = f"<cpe>{cpe}</cpe>" if cpe else ""
    return (f'<port protocol="tcp" portid="{n}"><state state="open"/>'
            f'<service name="{name}" product="{product}" version="{version}">{c}</service></port>')


def test_apache_2449_matches_the_cve_pack_that_sets_up_the_vulnerable_config():
    r = scan_match.match_service({"port": 80, "name": "http", "product": "Apache httpd", "version": "2.4.49",
                                  "cpes": ["cpe:/a:apache:http_server:2.4.49"]})
    assert r["status"] == "reproducible" and r["pack_id"] == "cve-2021-41773" and r["cve_pack_id"] == "cve-2021-41773"
    assert r["params"] == {}


def test_apache_2450_matches_its_own_cve_pack():
    r = scan_match.match_service({"port": 80, "product": "Apache httpd", "version": "2.4.50",
                                  "cpes": ["cpe:/a:apache:http_server:2.4.50"]})
    assert r["status"] == "reproducible" and r["pack_id"] == "cve-2021-42013"


def test_an_unknown_apache_version_is_approximate_and_says_what_changed():
    r = scan_match.match_service({"port": 80, "product": "Apache httpd", "version": "2.4.46",
                                  "cpes": ["cpe:/a:apache:http_server:2.4.46"]})
    assert r["status"] == "approximate" and r["pack_id"] == "apache-httpd"
    assert r["params"] == {"version": "2.4.49"} and "2.4.46" in r["note"] and "2.4.49" in r["note"]


def test_a_product_without_a_pack_is_a_stub_not_a_silent_miss():
    r = scan_match.match_service({"port": 25, "product": "Postfix smtpd", "version": "3.4.13",
                                  "cpes": ["cpe:/a:postfix:postfix:3.4.13"]})
    assert r["status"] == "stub" and r["pack_id"] is None and "No pack" in r["note"]


def test_an_unidentified_service_is_unknown():
    r = scan_match.match_service({"port": 9999, "name": "abyss"})
    assert r["status"] == "unknown" and r["pack_id"] is None


def test_product_text_without_a_cpe_still_matches_through_the_alias_table():
    r = scan_match.match_service({"port": 80, "product": "Apache httpd", "version": "2.4.49 ((Unix))"})
    assert r["status"] == "reproducible" and r["pack_id"] == "cve-2021-41773"


def test_a_host_is_only_as_reproducible_as_its_weakest_service():
    m = scan_match.match_host([
        {"port": 80, "product": "Apache httpd", "version": "2.4.49", "cpes": ["cpe:/a:apache:http_server:2.4.49"]},
        {"port": 25, "product": "Postfix smtpd", "version": "3.4.13", "cpes": ["cpe:/a:postfix:postfix:3.4.13"]},
    ])
    assert m["status"] == "stub" and [p["id"] for p in m["packs"]] == ["cve-2021-41773"]


def test_the_same_pack_is_attached_once():
    s = {"product": "Apache httpd", "version": "2.4.49", "cpes": ["cpe:/a:apache:http_server:2.4.49"]}
    m = scan_match.match_host([{"port": 80, **s}, {"port": 8080, **s}])
    assert len(m["packs"]) == 1


def test_importing_a_scan_returns_packs_status_and_per_port_notes():
    text = _xml(
        _host("10.0.0.5", _port(80, "http", "Apache httpd", "2.4.49", "cpe:/a:apache:http_server:2.4.49"), name="web"),
        _host("10.0.0.6", _port(22, "ssh", "OpenSSH", "8.2p1")),
    )
    machines = importers.parse(text)["machines"]
    web, ssh = machines
    assert web["scan_status"] == "reproducible" and web["packs"] == [{"id": "cve-2021-41773", "params": {}}]
    assert web["suggested_pack"] == "cve-2021-41773" and web["services"][0]["port"] == 80
    assert ssh["scan_status"] == "unknown" and ssh["packs"] == []


def test_every_attached_pack_is_valid_for_a_real_node():
    """What the import attaches must pass the real pack checks, or the lab would fail to build."""
    from labforge_core.packs import get_registry
    from labforge_core.packs.params import resolve_params

    text = _xml(_host("10.0.0.5", _port(80, "http", "Apache httpd", "2.4.46", "cpe:/a:apache:http_server:2.4.46")))
    attached = importers.parse(text)["machines"][0]["packs"][0]
    pack = get_registry().get(attached["id"])
    resolve_params(pack, attached["params"])
