"""MAC pinning and lab-NIC provisioner for Windows guests on vmware_desktop.

Vagrant's own Windows guest cap refuses to set private_network IPs on
vmware_desktop. Our workaround is: pin a stable MAC in the .vmx, then run
labforge_set_lab_nic.ps1 first thing to put the IP on the adapter with
that MAC. These tests pin the shape of the generated bundle.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import zipfile

import pytest
from labforge_schema import (
    Credentials,
    LabConfig,
    NodeConfig,
    NodeType,
    OsType,
    Position,
    Provider,
    TopologyNode,
)

from labforge_core.services.generator import (
    _lab_mac,
    _prefix_from_netmask,
    generate_zip,
)


def _node(node_type: NodeType, hostname: str, ip: str, os_type: OsType, roles=None) -> TopologyNode:
    return TopologyNode(
        id=hostname.lower(),
        type=node_type,
        label=hostname,
        position=Position(x=0.0, y=0.0),
        config=NodeConfig(
            hostname=hostname,
            os=os_type,
            ip=ip,
            memory_mb=4096,
            cpus=2,
            credentials=Credentials(username="administrator", password="LabForge2024!"),
            roles=roles or [],
        ),
    )


def test_lab_mac_stays_in_vmware_manual_range():
    mac = _lab_mac("some-lab", "dc01", 0)
    assert len(mac) == 12
    assert mac.startswith("005056")
    host = int(mac[6:], 16)
    # VMware's manual-assignment range is 00:50:56:00:00:00 - 00:50:56:3F:FF:FF.
    assert host <= 0x3FFFFF


def test_lab_mac_stable_and_distinct():
    a = _lab_mac("lab-a", "dc01", 0)
    assert a == _lab_mac("lab-a", "dc01", 0)
    assert a != _lab_mac("lab-a", "dc01", 1)
    assert a != _lab_mac("lab-a", "wks01", 0)
    assert a != _lab_mac("lab-b", "dc01", 0)


def test_lab_mac_lab_id_separates_copies_of_the_same_template():
    # S45: two labs built from the same template must not share a MAC on
    # the same vmnet; a collision trips Windows DAD and the second build
    # hangs. Including lab_id in the seed splits the copies.
    plain = _lab_mac("same-template", "dc01", 0)
    assert _lab_mac("same-template", "dc01", 0, lab_id=7) != plain
    assert _lab_mac("same-template", "dc01", 0, lab_id=7) != _lab_mac(
        "same-template", "dc01", 0, lab_id=8
    )
    # Same lab id, same tuple: deterministic.
    assert _lab_mac("same-template", "dc01", 0, lab_id=7) == _lab_mac(
        "same-template", "dc01", 0, lab_id=7
    )
    # No lab_id = old behaviour (download-zip path).
    assert _lab_mac("same-template", "dc01", 0, lab_id=None) == plain


def test_prefix_from_netmask_covers_common_cases():
    assert _prefix_from_netmask("255.255.255.0") == 24
    assert _prefix_from_netmask("255.255.0.0") == 16
    assert _prefix_from_netmask(None) is None
    assert _prefix_from_netmask("nonsense") is None


@pytest.fixture
def windows_vmware_topology() -> LabConfig:
    return LabConfig(
        name="windows-vmware-mac-test",
        network_cidr="192.168.56.0/24",
        provider=Provider.VMWARE,
        nodes=[
            _node(NodeType.DOMAIN_CONTROLLER, "DC01", "192.168.56.10", OsType.WINDOWS_SERVER_2019),
            _node(NodeType.WORKSTATION, "WKS01", "192.168.56.20", OsType.WINDOWS_10, roles=["domain-joined"]),
        ],
    )


def test_bundle_pins_mac_and_ships_lab_nic_script(windows_vmware_topology):
    data = generate_zip(windows_vmware_topology)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "provision/labforge_set_lab_nic.ps1" in names, (
        "Windows-on-VMware lab must ship the lab-NIC fixer script"
    )
    # Every DC and workstation private_network line pins a MAC in VMware's
    # manual range so our provisioner can match the adapter.
    dc_mac = _lab_mac(windows_vmware_topology.name, "DC01", 0)
    wks_mac = _lab_mac(windows_vmware_topology.name, "WKS01", 0)
    assert f'mac: "{dc_mac}"' in vagrantfile
    assert f'mac: "{wks_mac}"' in vagrantfile
    # Each Windows guest gets a labforge-lab-nic-<n> provisioner invoking
    # the script with the matching MAC + IP + prefix.
    assert 'labforge-lab-nic-1' in vagrantfile
    assert 'path: "provision/labforge_set_lab_nic.ps1"' in vagrantfile
    assert '"192.168.56.10"' in vagrantfile
    assert '"192.168.56.20"' in vagrantfile


def test_windows_bundle_owns_the_rename_not_vagrant(windows_vmware_topology):
    # Vagrant's own Windows rename step raises WinRM connection refused with
    # no retry on vmware_desktop (debug log of 1f13f1e, same shape on
    # 2506a76). We skip m.vm.hostname for Windows guests and rename in a task
    # inside Windows, after Vagrant has closed its connection.
    data = generate_zip(windows_vmware_topology)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "provision/labforge_set_hostname.ps1" in names
    assert 'path: "provision/labforge_set_hostname.ps1"' in vagrantfile
    # No m.vm.hostname for either Windows guest.
    assert 'm.vm.hostname = "DC01"' not in vagrantfile
    assert 'm.vm.hostname = "WKS01"' not in vagrantfile
    # Vagrant must not restart the machine: it would have to log in right after the rename, and a
    # refused login there ended a real build. The order matters for each machine.
    assert "reboot: true" not in vagrantfile
    for host in ("DC01", "WKS01"):
        machine = vagrantfile.split(f'config.vm.define "{host}"')[1].split("config.vm.define")[0]
        steps = ['"labforge-first-login"', '"labforge-lab-nic-1"', '"labforge-network-ready"', '"labforge-set-hostname"',
                 '"labforge-renamed"', f'w.computer_name = "{host}"', f"provision_{host.lower()}.ps1"]
        places = [machine.index(step) for step in steps]
        assert places == sorted(places), host


def test_the_rename_waits_until_vagrant_has_let_go(windows_vmware_topology):
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        script = zf.read("provision/labforge_set_hostname.ps1").decode("utf-8")
    outer, inner = script.split("$body = @'")[0] + script.split("\n'@\n")[1], script.split("$body = @'")[1].split("\n'@\n")[0]
    for command in ("Rename-Computer -NewName", "shutdown /r"):
        assert command not in outer
        assert command in inner
    assert inner.index("Start-Sleep") < inner.index("Rename-Computer -NewName") < inner.index("shutdown /r")


def test_only_windows_labs_get_the_waiting_step():
    topo = LabConfig(
        name="linux-only", network_cidr="192.168.56.0/24", provider=Provider.VMWARE,
        nodes=[_node(NodeType.SERVER, "web", "192.168.56.10", OsType.UBUNTU_2204)],
    )
    with zipfile.ZipFile(io.BytesIO(generate_zip(topo))) as zf:
        assert "LabForgeWindowsReady" not in zf.read("Vagrantfile").decode("utf-8")


def test_virtualbox_windows_bundle_does_not_pin_mac_or_ship_script():
    topo = LabConfig(
        name="windows-vbox-mac-test",
        network_cidr="192.168.56.0/24",
        provider=Provider.VIRTUALBOX,
        nodes=[_node(NodeType.DOMAIN_CONTROLLER, "DC01", "192.168.56.10", OsType.WINDOWS_SERVER_2019)],
    )
    data = generate_zip(topo)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "provision/labforge_set_lab_nic.ps1" not in names
    assert "labforge-lab-nic-" not in vagrantfile
    assert "005056" not in vagrantfile


def test_nat_mac_and_nat_ip_stable_and_distinct():
    from labforge_core.services.generator import _nat_ip, _nat_mac

    # Deterministic for the same tuple.
    assert _nat_mac("lab", "DC01", lab_id=7) == _nat_mac("lab", "DC01", lab_id=7)
    # Distinct per host; distinct per lab_id.
    assert _nat_mac("lab", "DC01", lab_id=7) != _nat_mac("lab", "WKS01", lab_id=7)
    assert _nat_mac("lab", "DC01", lab_id=7) != _nat_mac("lab", "DC01", lab_id=8)
    # VMware manual-OUI range.
    nat = _nat_mac("lab", "DC01", lab_id=7)
    assert nat.startswith("005056")
    assert int(nat[6:], 16) <= 0x3FFFFF

    # Lab MAC and NAT MAC for the same host must not collide.
    from labforge_core.services.generator import _lab_mac
    assert _lab_mac("lab", "DC01", 0, lab_id=7) != _nat_mac("lab", "DC01", lab_id=7)

    # NAT IP: lower-half of /24, skipping .1 and .2, no duplicates on one run.
    taken: set[str] = set()
    ips = [
        _nat_ip("192.168.28.0", 24, "lab", h, taken, lab_id=7) or ""
        for h in ("DC01", "WKS01", "WKS02", "WKS03")
    ]
    for ip in ips:
        taken.add(ip)
    assert len(set(ips)) == len(ips)
    for ip in ips:
        octet = int(ip.split(".")[3])
        assert 3 <= octet <= 127


def test_vmware_windows_emits_nat_pinning_with_host_subnet():

    from labforge_schema import (
        Credentials,
        LabConfig,
        NodeConfig,
        NodeType,
        OsType,
        Position,
        Provider,
        TopologyNode,
    )

    from labforge_core.services.generator import generate_artifacts

    def _n(host, ip):
        return TopologyNode(id=host.lower(), type=NodeType.DOMAIN_CONTROLLER, label=host, position=Position(x=0.0,y=0.0),
            config=NodeConfig(hostname=host, os=OsType.WINDOWS_SERVER_2019, ip=ip, memory_mb=4096, cpus=2,
                credentials=Credentials(username='administrator', password='LabForge2024!')))

    topo = LabConfig(name='basic-ad', network_cidr='192.168.95.0/24', provider=Provider.VMWARE,
        nodes=[_n('DC01','192.168.95.10'), _n('WKS01','192.168.95.11')])
    arts = generate_artifacts(topo, lab_id=42, host_nat_subnet='192.168.28.0', host_nat_prefix=24)
    v = arts.vagrantfile
    # Both VMs get base_mac/base_address and winrm.host, each unique.
    base_macs = re.findall(r"v\.base_mac\s*=\s*\"([^\"]+)\"", v)
    base_addrs = re.findall(r"v\.base_address\s*=\s*\"([^\"]+)\"", v)
    winrm_hosts = re.findall(r"m\.winrm\.host\s*=\s*\"([^\"]+)\"", v)
    assert len(base_macs) == 2 and len(set(base_macs)) == 2
    assert len(base_addrs) == 2 and len(set(base_addrs)) == 2
    assert winrm_hosts == base_addrs  # winrm.host mirrors base_address
    # NAT IPs land inside 192.168.28.3-127.
    for ip in base_addrs:
        oct4 = int(ip.split(".")[3])
        assert ip.startswith("192.168.28.") and 3 <= oct4 <= 127

    # Download-zip path (no host context): no base_mac / base_address emitted.
    arts_zip = generate_artifacts(topo, lab_id=42)
    v_zip = arts_zip.vagrantfile
    assert "v.base_mac" not in v_zip
    assert "v.base_address" not in v_zip
    assert "m.winrm.host" not in v_zip


def test_vmware_linux_gets_a_reserved_address_too():
    # the-beacon and dfir-lab on a Windows computer: "not yet ready for SSH" right after the hostname was set.

    from labforge_core.services.generator import generate_artifacts
    from labforge_core.services.template_loader import get_template

    for name in ("the-beacon", "dfir-lab", "qilin-affiliate-replay"):
        topo = get_template(name)
        v = generate_artifacts(topo, lab_id=3, host_nat_subnet="192.168.28.0", host_nat_prefix=24).vagrantfile
        machines = v.count("config.vm.define ")
        macs = re.findall(r'v\.base_mac = "([^"]+)"', v)
        ips = re.findall(r'v\.base_address = "([^"]+)"', v)
        assert machines == len(set(macs)) == len(set(ips)) >= 1, name
        assert "v.base_address" not in generate_artifacts(topo, lab_id=3).vagrantfile


def test_a_reserved_address_is_used_without_looking_it_up():
    # the-beacon on a Windows computer: the machine was up at its reserved address, but Vagrant's utility
    # cannot find reservations on 64-bit Windows, and waited for an address for ever.

    from labforge_core.services.generator import generate_artifacts
    from labforge_core.services.template_loader import get_template

    for name in ("the-beacon", "dfir-lab", "basic-ad", "qilin-affiliate-replay"):
        topo = get_template(name)
        v = generate_artifacts(topo, lab_id=3, host_nat_subnet="192.168.28.0", host_nat_prefix=24).vagrantfile
        machines = v.split("config.vm.define ")[1:]
        for m in machines:
            reserved = re.findall(r'v\.base_address = "([^"]+)"', m)
            assert re.findall(r'm\.(?:ssh|winrm)\.host = "([^"]+)"', m) == reserved and len(reserved) == 1, name
            assert "v.enable_vmrun_ip_lookup = true" in m and "v.enable_vmrun_ip_lookup = false" not in m, name
        # Without a reservation the lease file is the only place that gives the NAT address.
        plain = generate_artifacts(topo, lab_id=3).vagrantfile
        assert "m.ssh.host" not in plain and "v.enable_vmrun_ip_lookup = true" not in plain, name


def test_questions_for_output_are_short(windows_vmware_topology):
    # With Vagrant's own 30 minutes per question, a machine that reports a finished command only on the
    # next question holds up the build for that long (dfir-lab, 28 December: 70 s per login with 60 s).
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "session_opts.merge(operation_timeout: 10)" in vagrantfile
    for message in ("CommandOutput", "KeepAlive"):
        assert f"WinRM::WSMV::{message}.prepend(LabForgeShortQuestion)" in vagrantfile


LOST_ANSWER_CHECK = r"""
require "timeout"
class HTTPClient
  TimeoutError = Class.new(RuntimeError)
  ReceiveTimeoutError = Class.new(TimeoutError)
  KeepAliveDisconnected = Class.new(StandardError)
end
module WinRM
  WinRMAuthorizationError = Class.new(StandardError)
  class WinRMWSManFault < StandardError
    attr_reader :fault_code
    def initialize(code) = (super(code); @fault_code = code)
  end
end
MODULE
class Reader
  prepend LabForgeLostAnswer
  def initialize(steps) = @transport = Struct.new(:steps, :asked) {
    def send_request(_)
      self.asked += 1
      step = steps.shift
      raise step if step.is_a?(Exception)
      step == :silent ? sleep : step
    end
  }.new(steps, 0)
  def ask
    answer = begin
      send_get_output_message("question")
    rescue StandardError => e
      "#{e.class} #{e.message}"
    end
    "#{answer} after #{@transport.asked}"
  end
end
nothing_new = -> { WinRM::WinRMWSManFault.new("2150858793") }
puts Reader.new([nothing_new.call, nothing_new.call, "output"]).ask
puts Reader.new([:silent, Errno::ECONNREFUSED.new, WinRM::WinRMAuthorizationError.new, "output"]).ask
puts Reader.new([:silent, WinRM::WinRMWSManFault.new("2150858843")]).ask
puts Reader.new([RuntimeError.new("something else")]).ask
"""


def test_an_answer_that_got_lost_is_asked_for_again(windows_vmware_topology, tmp_path):
    # basic-ad, 28 December: WKS02 restarted after joining the domain, and the build waited for the
    # answer to a question from before the restart. "2150858843" is Windows saying the script is gone;
    # that has to reach Vagrant, which then runs the script again.
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "WinRM::WSMV::ReceiveResponseReader.prepend(LabForgeLostAnswer)" in vagrantfile
    ruby = shutil.which("ruby")
    if not ruby:
        pytest.skip("needs ruby")
    start = vagrantfile.index("  module LabForgeLostAnswer")
    module = vagrantfile[start:vagrantfile.index("  WinRM::WSMV::ReceiveResponseReader", start)]
    script = tmp_path / "check.rb"
    script.write_text(LOST_ANSWER_CHECK.replace("MODULE", module), encoding="utf-8")
    env = {**os.environ, "LABFORGE_ANSWER_WAIT": "0.3", "LABFORGE_ANSWER_PAUSE": "0"}
    out = subprocess.run([ruby, str(script)], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    said = "    Windows did not answer (HTTPClient::ReceiveTimeoutError), asking again"
    assert out.stdout.splitlines() == [
        "output after 3",
        said, "output after 4",
        said, "WinRM::WinRMWSManFault 2150858843 after 2",
        "RuntimeError something else after 1",
    ]


CUT_OFF_CHECK = r"""
MODULE
Ui = Struct.new(:lines) { def detail(t) = lines << t }
Machine = Struct.new(:ui)
class Base
  attr_reader :runs
  def config = Struct.new(:path).new(@path)
  def provision_winrm(_) = (@runs += 1; step = @steps.shift; raise step if step)
end
class Setup < Base
  prepend LabForgeCutOff
  def initialize(path, steps) = (@path, @steps, @runs, @machine = path, steps, 0, Machine.new(Ui.new([])))
  def try
    provision_winrm("")
    "ok after #{runs}"
  rescue StandardError => e
    "#{e.message} after #{runs}"
  end
end
$looks = []
def LabForgeCutOff.look(_) = $looks.size > 1 ? $looks.shift : $looks.first
def LabForgeCutOff.ask(*) = "why"
def run(looks, *steps, path: "provision/provision_dc01.ps1")
  $looks = looks
  Setup.new(path, steps).try
end
gone = RuntimeError.new("exit 1")
puts run([[0, 0, 0, 0]])
puts run([[0, 0, 0, 0], [1, 0, 0, 1], nil, [1, 0, 0, 0]], gone)
puts run([[0, 0, 0, 0], [1, 1, 0, 0]], gone)
puts run([[1, 1, 0, 0], [2, 1, 1, 1]], gone)
puts run([[1, 1, 0, 1], [2, 1, 0, 1]], gone)
puts run([[0, 0, 0, 0], [1, 0, 0, 0]], gone, gone, gone, gone)
puts run([nil, [1, 0, 0, 0]], gone)
puts run([[0, 0, 0, 0], [1, 0, 0, 0]], gone, path: "provision/other.ps1")
"""


def test_vmware_does_not_update_its_tools_during_a_build(windows_vmware_topology):
    # telecom-ad, 28 December: VMwareToolsUpgrader.exe restarted MSSQL01 22 seconds into its setup script.
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    machines = vagrantfile.count('v.vmx["memsize"]')
    assert machines
    assert vagrantfile.count('v.vmx["tools.upgrade.policy"] = "manual"') == machines


def test_a_setup_script_cut_off_by_a_restart_runs_again(windows_vmware_topology, tmp_path):
    # basic-ad, 28 December: Windows restarted DC01 while it installed the domain role, and the build
    # ended. A script that failed by itself must still end the build.
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
        scripts = [zf.read(n).decode("utf-8") for n in zf.namelist() if re.search(r"provision/provision_.*\.ps1$", n)]
    assert "Shell::Provisioner.prepend(LabForgeCutOff)" in vagrantfile
    assert scripts
    for body in scripts:
        assert "LabForgeThisStart" in body and "RegistryOptions]::Volatile" in body
        for word in ("start", "complete", "FINISHED WITH ERRORS"):
            assert f'"=== LabForge provisioner {word} for ' in body
    ruby = shutil.which("ruby")
    if not ruby:
        pytest.skip("needs ruby")
    start = vagrantfile.index("  module LabForgeCutOff")
    module = vagrantfile[start:vagrantfile.index("  VagrantPlugins::Shell::Provisioner.prepend(LabForgeCutOff)", start)]
    script = tmp_path / "check.rb"
    script.write_text(CUT_OFF_CHECK.replace("MODULE", module), encoding="utf-8")
    env = {**os.environ, "LABFORGE_LOOK_PAUSE": "0.01"}
    out = subprocess.run([ruby, str(script)], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.splitlines() == [
        "ok after 1",
        "ok after 2",  # cut off by a restart
        "ok after 1",  # finished, only the answer was lost
        "exit 1 after 1",  # the script reported errors itself
        "exit 1 after 1",  # stopped, but Windows did not restart
        "exit 1 after 3",  # not for ever
        "exit 1 after 1",  # the machine could not be asked before
        "exit 1 after 1",  # some other script
    ]


def test_a_slow_first_start_gets_one_restart_and_only_there(windows_vmware_topology):
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    first = vagrantfile.index('"labforge-first-login"')
    assert "w.restart_if_slow = true" in vagrantfile[first:first + 150]
    logins = vagrantfile.count('provision "labforge-first-login"')
    assert logins and vagrantfile.count("w.restart_if_slow = true") == logins


def test_the_first_small_scripts_are_tried_again_and_no_others(windows_vmware_topology):
    # basic-ad, 28 December: the rename step ended a build with exit code 1 and without a word.
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
        scripts = [zf.read(f"provision/labforge_set_{n}.ps1").decode("utf-8") for n in ("hostname", "lab_nic")]
    assert "VagrantPlugins::Shell::Provisioner.prepend(LabForgeTryAgain)" in vagrantfile
    assert r"REPEATABLE = /\Alabforge-(set-hostname|lab-nic-\d+)\z/" in vagrantfile
    for script in scripts:
        assert "trap {" in script and "Start-Sleep -Seconds 3" in script
    # A second try must not disturb a rename that is already on its way.
    assert scripts[0].index('.State -eq "Running"') < scripts[0].index("Register-ScheduledTask")


FIRMWARE_CRASH_CHECK = r"""
require "tmpdir"
class Driver
  attr_accessor :state, :starts, :broken
  def initialize(state) = (@state, @starts, @broken = state, [], 0)
  def read_state = (@broken > 0 ? (@broken -= 1; raise "vmrun failed") : @state)
  def start(gui) = (@starts << gui; @state = @after || :running)
  def after=(s); @after = s; end
end
Ui = Struct.new(:lines) { def detail(t) = lines << t }
Machine = Struct.new(:name, :provider_name, :id, :provider, :provider_config, :ui)
def machine(name, state, log, provider: :vmware_desktop)
  dir = Dir.mktmpdir
  File.write(File.join(dir, "vmware.log"), log) if log
  Machine.new(name, provider, File.join(dir, "a.vmx"), Struct.new(:driver).new(Driver.new(state)),
              Struct.new(:gui).new(true), Ui.new([]))
end
crash = "x\n" * 200_000 + "[msg.efi.exception] The firmware encountered an unexpected exception.\n" + "end\n" * 60
crashed = machine(:a, :not_running, crash)
on_purpose = machine(:b, :not_running, "guest shut down\n" * 50)
running = machine(:c, :running, crash)
no_log = machine(:d, :not_running, nil)
other = machine(:e, :not_running, crash, provider: :virtualbox)
again = machine(:f, :not_running, crash).tap { |m| m.provider.driver.after = :not_running }
shaky = machine(:g, :not_running, crash).tap { |m| m.provider.driver.broken = 2 }
all = [crashed, on_purpose, running, no_log, other, again, shaky]
2.times { all.each { |m| LabForgeFirmwareCrash.watch(m) } }
sleep 0.5
puts all.map { |m| m.provider.driver.starts.size }.join(" ")
puts crashed.provider.driver.starts.inspect, crashed.ui.lines
"""


def test_a_machine_is_started_again_only_after_a_firmware_crash(windows_vmware_topology, tmp_path):
    # basic-ad, 28 December: VMware's firmware crashed while WKS02 restarted, and the build waited for
    # a machine that was switched off.
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "LabForgeFirmwareCrash.watch(@machine)" in vagrantfile
    assert "the machine is switched off" in vagrantfile
    ruby = shutil.which("ruby")
    if not ruby:
        pytest.skip("needs ruby")
    start = vagrantfile.index("  module LabForgeFirmwareCrash")
    module = vagrantfile[start:vagrantfile.index("  # Where VMware runs on top of Hyper-V", start)]
    # No pause between looks: Ruby's sleep(0) returns at once.
    script = tmp_path / "check.rb"
    script.write_text(module + FIRMWARE_CRASH_CHECK, encoding="utf-8")
    env = {**os.environ, "LABFORGE_WATCH_PAUSE": "0"}
    out = subprocess.run([ruby, str(script)], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert lines[0] == "1 0 0 0 0 3 1"
    assert lines[1] == "[true]"
    assert "starting it again (1 of 3)" in lines[2]


FROZEN_START_CHECK = r"""
require "tmpdir"
class Driver
  attr_reader :calls
  def initialize(log) = (@log, @calls = log, [])
  protected
  def host_vmx_path = "C:/a.vmx"
  def vmrun(*command, **_) = (@calls << command; File.write(@log, "Tools: Changing running status: 0 => 1.\n", mode: "a") if @log)
end
Ui = Struct.new(:lines) { def detail(t) = lines << t }
Machine = Struct.new(:name, :provider_name, :id, :provider, :data_dir, :ui)
def machine(name, log, provider: :vmware_desktop, set_up: false)
  dir = Dir.mktmpdir
  path = File.join(dir, "vmware.log")
  File.write(path, log) if log
  File.write(File.join(dir, "action_provision"), "1") if set_up
  Machine.new(name, provider, File.join(dir, "a.vmx"), Struct.new(:driver).new(Driver.new(log && path)), dir, Ui.new([]))
end
up = "Tools: Changing running status: 0 => 1.\nGuest: vm3d: 1 monitors active\n"
gone = up + "Tools: Changing running status: 1 => 0.\n"
frozen = machine(:a, gone)
healthy = machine(:b, up)
back = machine(:c, gone + "Tools: Changing running status: 0 => 1.\n")
done = machine(:d, gone, set_up: true)
no_log = machine(:e, nil)
other = machine(:f, gone, provider: :virtualbox)
busy = machine(:g, gone)
all = [frozen, healthy, back, done, no_log, other, busy]
2.times { all.each { |m| LabForgeFrozenStart.watch(m) } }
30.times do |i|
  File.write(File.join(File.dirname(busy.id), "vmware.log"), "Guest: step #{i}\n", mode: "a")
  File.write(File.join(File.dirname(frozen.id), "vmware.log"), "GuestRpcSendTimedOut: message to toolbox timed out.\n", mode: "a")
  sleep 0.1
end
puts all.map { |m| m.provider.driver.calls.size }.join(" ")
puts frozen.provider.driver.calls.inspect, frozen.ui.lines
"""


def test_a_first_start_that_froze_is_reset(windows_vmware_topology, tmp_path):
    # basic-ad, 28 December: on a computer with Hyper-V, WKS01 stopped at the same driver twice.
    with zipfile.ZipFile(io.BytesIO(generate_zip(windows_vmware_topology))) as zf:
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "LabForgeFrozenStart.watch(machine)" in vagrantfile
    ruby = shutil.which("ruby")
    if not ruby:
        pytest.skip("needs ruby")
    start = vagrantfile.index("  module LabForgeFrozenStart")
    module = vagrantfile[start:vagrantfile.index("  # Before every script Vagrant asks", start)]
    script = tmp_path / "check.rb"
    script.write_text(module + FROZEN_START_CHECK, encoding="utf-8")
    env = {**os.environ, "LABFORGE_WATCH_PAUSE": "0.05", "LABFORGE_FROZEN_AFTER": "1"}
    out = subprocess.run([ruby, str(script)], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert lines[0] == "1 0 0 0 0 0 0"
    assert lines[1] == '[["reset", "C:/a.vmx", "hard"]]'
    assert "froze in its first start" in lines[2] and "(1 of 2)" in lines[2]
    del env["LABFORGE_FROZEN_AFTER"]
    out = subprocess.run([ruby, str(script)], env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.splitlines()[0] == "0 0 0 0 0 0 0", "off unless asked for"
