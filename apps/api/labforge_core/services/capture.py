"""Packet capture on a machine: tcpdump for a few seconds, kept as evidence (a pcap file)."""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

from labforge_core.services import evidence_store, machine_ops
from labforge_core.services.machine_ops import MachineOpError, check_hostname

MAX_SECONDS = 60
# Words, digits and the few symbols a BPF filter needs. No quotes, backslashes, semicolons or backticks.
_BPF_RE = re.compile(r"^[A-Za-z0-9 .:/()!&|=<>_\-\[\]]{0,200}$")


def check_filter(bpf: str) -> str:
    bpf = bpf.strip()
    if not _BPF_RE.match(bpf):
        raise MachineOpError("The filter has characters that are not allowed. Use something like tcp port 80")
    return bpf


def capture(workspace: Path, hostname: str, bpf: str, seconds: int, *, use_docker: bool, peer: str | None = None) -> dict[str, Any]:
    """Run tcpdump on ``hostname`` for ``seconds`` and keep the pcap. Blocks until it ends."""
    check_hostname(hostname)
    bpf = check_filter(bpf)
    if not 1 <= seconds <= MAX_SECONDS:
        raise MachineOpError(f"Capture for 1 to {MAX_SECONDS} seconds")
    path = "/tmp/labforge-capture.pcap"
    script = (
        "command -v tcpdump >/dev/null 2>&1 || { echo 'tcpdump is not installed on this machine' >&2; exit 127; }\n"
        f"rm -f {path}; timeout {seconds} tcpdump -i any -U -w {path} {shlex.quote(bpf) if bpf else ''} >/dev/null 2>&1\n"
        f"[ -s {path} ] || {{ echo 'Nothing was captured' >&2; exit 2; }}\n"
    )
    proc = machine_ops._run(workspace, hostname, script, use_docker=use_docker, timeout=seconds + 30)
    if proc.returncode != 0:
        raise MachineOpError(machine_ops._tail(proc) or "The capture failed")
    data = machine_ops.download(workspace, hostname, path, use_docker=use_docker)
    note = f"{bpf or 'all traffic'}, {seconds} s" + (f", edge to {peer}" if peer else "")
    return evidence_store.add(workspace, hostname, "capture", "Packet capture", "capture.pcap", data, extra={"note": note})
