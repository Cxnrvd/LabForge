"""What this computer can run: its CPU, memory and disk, and which bundled templates fit.

Everything is read from this computer and the bundled templates. Nothing is sent anywhere.
"""

from __future__ import annotations

import platform
import shutil
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any

from labforge_core.services import hostenv, hostmetrics
from labforge_core.services.estimate import estimate
from labforge_core.services.template_loader import list_templates

# A lab may use this share of the computer's memory before it counts as too big.
RAM_SHARE = 0.75


def cpu_model() -> str | None:
    """The processor's marketing name, or None when the system does not say."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, timeout=3, check=False
            ).stdout.strip()
            return out or None
        if sys.platform.startswith("linux"):
            for line in Path("/proc/cpuinfo").read_text(errors="replace").splitlines():
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip() or None
            return None
        return platform.processor() or None
    except Exception:
        return None


def fit(workspace_root: Path) -> dict[str, Any]:
    ram_total = hostenv.host_memory_mb()
    cores = hostmetrics.sample().get("cpu", {}).get("cores")
    probe = workspace_root
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        disk_free: float | None = round(shutil.disk_usage(probe).free / 1024**3, 1)
    except OSError:
        disk_free = None

    rows: list[dict[str, Any]] = []
    machine_ram: list[int] = []
    for t in list_templates():
        est = estimate(t, workspace_root, ram_total_mb=ram_total, disk_free_gb=disk_free)
        machine_ram.extend(int(m["ram_mb"]) for m in est["machines"])
        rows.append(
            {
                "id": t.id,
                "name": t.name,
                "machines": len(est["machines"]),
                "ram_mb": est["ram_mb"],
                "disk_gb": est["disk_gb"],
                "fits": not est["over_ram"] and not est["over_disk"],
                "reason": "memory" if est["over_ram"] else "disk" if est["over_disk"] else None,
            }
        )
    rows.sort(key=lambda r: (not r["fits"], r["ram_mb"], r["name"]))
    typical = statistics.median(machine_ram) if machine_ram else None
    tier = int(ram_total * RAM_SHARE // typical) if ram_total and typical else None
    return {
        "cpu": {"model": cpu_model(), "cores": cores},
        "ram_total_mb": ram_total,
        "disk_free_gb": disk_free,
        "typical_machine_mb": int(typical) if typical else None,
        "max_machines": tier,
        "templates": rows,
    }
