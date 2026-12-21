"""Importers: Vagrantfile, docker-compose and nmap XML."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from labforge_core.api.main import app
from labforge_core.services import importers

VAGRANT = '''
Vagrant.configure("2") do |config|
  config.vm.box = "ubuntu/jammy64"
  config.vm.define "web01" do |w|
    w.vm.network "private_network", ip: "10.10.0.10"
    w.vm.provision "shell", inline: "apt-get install -y apache2 php"
  end
  config.vm.define "db01" do |d|
    d.vm.network "private_network", ip: "10.10.0.20"
    d.vm.provision "shell", inline: "apt-get install -y mysql-server"
  end
  config.vm.define "jump01" do |j|
    j.vm.network "private_network", ip: "10.10.0.60"
  end
end
'''

COMPOSE = '''
services:
  web:
    image: nginx:1.25
    ports: ["8080:80"]
  db:
    image: mysql:5.7
    networks:
      lab:
        ipv4_address: 10.10.0.20
  odd:
    image: example/thing
'''

NMAP = '''<?xml version="1.0"?>
<nmaprun><host><status state="up"/><address addr="10.10.0.10" addrtype="ipv4"/>
<hostnames><hostname name="web01"/></hostnames>
<ports><port protocol="tcp" portid="22"><state state="open"/><service name="ssh"/></port>
<port protocol="tcp" portid="80"><state state="open"/><service name="http" product="Apache httpd" version="2.4.49"/></port></ports></host>
<host><address addr="10.10.0.77" addrtype="ipv4"/><ports><port protocol="tcp" portid="9999"><state state="closed"/></port></ports></host>
</nmaprun>'''


def test_vagrant_machines_and_choices():
    r = importers.parse(VAGRANT)
    assert r["kind"] == "vagrant"
    by = {m["host"]: m for m in r["machines"]}
    assert set(by) == {"web01", "db01", "jump01"}
    assert by["web01"]["ip"] == "10.10.0.10" and by["web01"]["os"] == "ubuntu_2204" and "apache" in by["web01"]["roles"]
    assert by["db01"]["type"] == "database"
    assert by["jump01"]["needs_choice"] is True and by["web01"]["needs_choice"] is False


def test_compose_services():
    by = {m["host"]: m for m in importers.parse(COMPOSE)["machines"]}
    assert by["db"]["ip"] == "10.10.0.20" and by["db"]["type"] == "database"
    assert by["web"]["type"] == "server" and by["odd"]["needs_choice"]


def test_nmap_only_hosts_with_open_ports():
    r = importers.parse(NMAP)
    assert r["kind"] == "nmap" and [m["host"] for m in r["machines"]] == ["web01"]
    m = r["machines"][0]
    assert m["open_ports"] == [22, 80] and m["type"] == "server"


def test_rejects_other_text_and_bad_xml():
    with pytest.raises(importers.ImportError_):
        importers.parse("hello world")
    with pytest.raises(importers.ImportError_):
        importers.parse("<nmaprun><host></nmaprun>")


def test_route():
    c = TestClient(app)
    assert c.post("/api/v1/import/parse", json={"text": COMPOSE}).json()["kind"] == "compose"
    assert c.post("/api/v1/import/parse", json={"text": "nope"}).status_code == 422
