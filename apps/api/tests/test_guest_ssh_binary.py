"""guest_exec must not fall into the slow `vagrant ssh` path just because the wrong ssh.exe was found."""

from __future__ import annotations

import io
import subprocess
import zipfile

from labforge_core.services import build_runner as br
from labforge_core.services import pack_verify
from labforge_core.services.generator import generate_zip
from labforge_core.services.template_loader import get_template


def test_windows_prefers_git_ssh_over_the_builtin_openssh(monkeypatch, tmp_path):
    git_ssh = tmp_path / "ssh.exe"
    git_ssh.write_text("")
    monkeypatch.setattr(br.hostenv, "is_windows", lambda: True)
    monkeypatch.setattr(br, "_GIT_SSH_CANDIDATES", (tmp_path / "missing.exe", git_ssh))
    monkeypatch.setattr(br.shutil, "which", lambda name: r"C:\Windows\System32\OpenSSH\ssh.exe")
    assert br._ssh_binary() == str(git_ssh)


def test_falls_back_to_path_ssh_when_git_is_absent(monkeypatch, tmp_path):
    monkeypatch.setattr(br.hostenv, "is_windows", lambda: True)
    monkeypatch.setattr(br, "_GIT_SSH_CANDIDATES", (tmp_path / "nope.exe",))
    monkeypatch.setattr(br.shutil, "which", lambda name: "/usr/bin/ssh")
    assert br._ssh_binary() == "/usr/bin/ssh"


def test_non_windows_uses_path_ssh(monkeypatch):
    monkeypatch.setattr(br.hostenv, "is_windows", lambda: False)
    monkeypatch.setattr(br.shutil, "which", lambda name: "/usr/bin/ssh")
    assert br._ssh_binary() == "/usr/bin/ssh"


def test_rejected_key_goes_straight_to_vagrant_without_a_slow_refresh(monkeypatch, tmp_path):
    folder = tmp_path / ".vagrant" / "machines" / "ap-target" / "vmware_desktop"
    folder.mkdir(parents=True)
    (folder / "id").write_text("C:/x/machine.vmx")
    refreshes: list[bool] = []

    def fake_info(ws, host, *, refresh=False):
        refreshes.append(refresh)
        return {"HostName": "127.0.0.1", "Port": "2222", "User": "vagrant", "IdentityFile": "k"}

    monkeypatch.setattr(br, "_ssh_binary", lambda: "ssh")
    monkeypatch.setattr(br, "_ssh_info", fake_info)
    calls: list[list[str]] = []

    def fake_run_killtree(argv, **k):
        calls.append(argv)
        if argv[0] == "ssh":
            return subprocess.CompletedProcess(argv, 255, "", "WARNING: UNPROTECTED PRIVATE KEY FILE!")
        return subprocess.CompletedProcess(argv, 0, "ok", "")

    monkeypatch.setattr(br, "_run_killtree", fake_run_killtree)
    proc = br.guest_exec(tmp_path, "ap-target", "true")
    assert proc.stdout == "ok"
    assert len(calls) == 2
    assert calls[0][0] == "ssh"
    assert calls[1][:3] == ["vagrant", "ssh", "ap-target"]
    assert refreshes == [False]


def test_a_long_check_script_reaches_the_machine_whole_and_short(monkeypatch, tmp_path):
    # dfir-lab, 28 December: the check of the Splunk server was a command of 9,440 characters, and the
    # ssh of Git for Windows handed over only a part of it ("unexpected EOF while looking for matching `)'").
    monkeypatch.setattr(br, "_ssh_binary", lambda: "ssh")
    monkeypatch.setattr(br, "_ssh_info", lambda *a, **k: {
        "HostName": "127.0.0.1", "Port": "2222", "User": "vagrant", "IdentityFile": "k"})
    sent: list[str] = []

    def run_here(argv, **k):
        sent.append(argv[-1])
        # The login shell of the machine, without sudo.
        return subprocess.run(["bash", "-c", 'sudo() { "$@"; }; export -f sudo; ' + argv[-1]],
                              capture_output=True, text=True, check=False)

    monkeypatch.setattr(br, "_run_killtree", run_here)
    script = "".join(f"lf_check_{i}() {{ echo \"line {i} it's $1\"; }}\n" for i in range(150)) + "lf_check_149 'a \"b\"'\n"
    proc = pack_verify.run_in_machine(tmp_path, "splunk01", script, use_docker=False, timeout=10)
    assert (proc.returncode, proc.stdout) == (0, "line 149 it's a \"b\"\n"), proc.stderr
    assert len(script) > 6000
    assert len(sent[0]) < 5000


def test_every_vmware_labs_checks_fit_on_the_command_line(monkeypatch, tmp_path):
    monkeypatch.setattr(br, "_ssh_binary", lambda: "ssh")
    monkeypatch.setattr(br, "_ssh_info", lambda *a, **k: {
        "HostName": "127.0.0.1", "Port": "2222", "User": "vagrant", "IdentityFile": "k"})
    sizes: list[int] = []

    def measure(argv, **k):
        sizes.append(len(argv[-1]))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(br, "_run_killtree", measure)
    for slug in ("basic-ad", "dfir-lab", "edge-breach-to-ransom", "identity-compromise-help-desk",
                 "qilin-affiliate-replay", "red-team-range", "telecom-ad-rts"):
        with zipfile.ZipFile(io.BytesIO(generate_zip(get_template(slug)))) as zf:
            names = [n for n in zf.namelist() if n.startswith("verify/") and n.endswith(".sh")]
            assert names, slug
            for name in names:
                pack_verify.run_in_machine(tmp_path, "m", zf.read(name).decode(), use_docker=False, timeout=5)
    assert max(sizes) < 6000


def test_a_command_waits_while_another_vagrant_has_the_machine(monkeypatch, tmp_path):
    locked = "Vagrant can't use the requested machine because it is locked! This means that another"
    answers = [(1, locked), (1, locked), (0, "")]
    monkeypatch.setattr(br.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        br, "_run_killtree", lambda argv, **k: subprocess.CompletedProcess(argv, *(lambda a: (a[0], "", a[1]))(answers.pop(0)))
    )
    assert br._vagrant_when_free(["vagrant", "ssh", "kali"], tmp_path, 90).returncode == 0
    assert answers == []


def test_any_other_failure_is_not_tried_again(monkeypatch, tmp_path):
    calls: list[int] = []

    def fail(argv, **k):
        calls.append(1)
        return subprocess.CompletedProcess(argv, 1, "", "no such machine")

    monkeypatch.setattr(br, "_run_killtree", fail)
    assert br._vagrant_when_free(["vagrant", "ssh", "kali"], tmp_path, 90).returncode == 1
    assert calls == [1]


def test_finds_the_ssh_of_a_git_that_is_not_in_program_files(monkeypatch, tmp_path):
    monkeypatch.setattr(br.hostenv, "is_windows", lambda: True)
    monkeypatch.setattr(br, "_GIT_SSH_CANDIDATES", (tmp_path / "nope.exe",))
    monkeypatch.setattr(br.shutil, "which", lambda name: None)
    own = tmp_path / "Local" / "Programs" / "Git" / "usr" / "bin" / "ssh.exe"
    own.parent.mkdir(parents=True)
    own.write_text("")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert br._ssh_binary() == str(own)

    monkeypatch.delenv("LOCALAPPDATA")
    other = tmp_path / "Tools" / "Git"
    (other / "usr" / "bin").mkdir(parents=True)
    (other / "usr" / "bin" / "ssh.exe").write_text("")
    for git in (other / "cmd" / "git.exe", other / "mingw64" / "bin" / "git.exe"):
        monkeypatch.setattr(br.shutil, "which", lambda name, git=git: str(git) if name == "git" else "builtin-ssh")
        assert br._ssh_binary() == str(other / "usr" / "bin" / "ssh.exe")


def test_known_hosts_go_nowhere_and_leave_no_file_named_nul(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(br, "_ssh_info", lambda *a, **k: {"HostName": "h", "Port": "22", "User": "u", "IdentityFile": "k"})
    monkeypatch.setattr(br, "_run_killtree", lambda argv, **k: asked.append(argv) or br.subprocess.CompletedProcess(argv, 0, "", ""))
    for windows, ssh, nowhere in (
        (True, r"C:\Program Files\Git\usr\bin\ssh.exe", "/dev/null"),
        (True, r"C:\Windows\System32\OpenSSH\ssh.exe", "NUL"),
        (False, "/usr/bin/ssh", "/dev/null"),
    ):
        monkeypatch.setattr(br.hostenv, "is_windows", lambda windows=windows: windows)
        monkeypatch.setattr(br, "_ssh_binary", lambda ssh=ssh: ssh)
        br.guest_exec(tmp_path, "host", "true")
        assert f"UserKnownHostsFile={nowhere}" in asked[-1]
