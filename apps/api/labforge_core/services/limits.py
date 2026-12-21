"""Launch quotas, and deleting stopped labs that are older than the limit.

Pausing idle labs lives in ``services.lab_insights`` (its policy, activity and keep-running flag);
the Limits page reads and writes that policy through ``hub_settings``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from labforge_schema import LabConfig
from sqlmodel import Session, col, select

from labforge_core.models import Lab
from labforge_core.services import hub_settings
from labforge_core.settings import get_settings

_LOGGER = logging.getLogger("labforge.limits")
ACTIVE = ("building", "running", "partial")


def check_launch(session: Session, topology: LabConfig, *, replacing: bool = False) -> str | None:
    """A sentence naming the quota the lab would break, or None. Disk uses the planning estimate."""
    quota = hub_settings.get_limits(session).quota
    machines = [n for n in topology.nodes if n.type.value != "internet"]
    if quota.max_machines is not None and len(machines) > quota.max_machines:
        return f"This lab has {len(machines)} machines and the limit is {quota.max_machines}."
    cpu = sum(n.config.cpus for n in machines)
    if quota.max_cpu is not None and cpu > quota.max_cpu:
        return f"This lab asks for {cpu} CPUs and the limit is {quota.max_cpu}."
    ram_gb = sum(n.config.memory_mb for n in machines) / 1024
    if quota.max_ram_gb is not None and ram_gb > quota.max_ram_gb:
        return f"This lab asks for {ram_gb:.0f} GB of RAM and the limit is {quota.max_ram_gb} GB."
    if quota.max_disk_gb is not None:
        from labforge_core.services import estimate

        disk = estimate.estimate(topology, get_settings().workspace_root)["disk_gb"]
        if disk > quota.max_disk_gb:
            return f"This lab needs about {disk:g} GB of disk and the limit is {quota.max_disk_gb} GB."
    if quota.max_labs is not None and not replacing:
        active = len(session.exec(select(Lab).where(col(Lab.status).in_(ACTIVE))).all())
        if active >= quota.max_labs:
            return f"{active} labs are already building or running and the limit is {quota.max_labs}."
    return None


def sweep(session: Session, *, now: datetime | None = None) -> list[int]:
    """Delete stopped labs older than the limit, except the ones kept running. Returns the lab ids."""
    from pathlib import Path

    from labforge_core.services import lab_insights
    from labforge_core.services.build_runner import destroy_lab

    days = hub_settings.get_limits(session).idle.delete_stopped_days
    if not days:
        return []
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    deleted: list[int] = []
    for lab in session.exec(select(Lab).where(Lab.status == "stopped")).all():
        ws = Path(lab.workspace_path) if lab.workspace_path else None
        if lab_insights.keep_running(ws):
            continue
        updated = lab.updated_at if lab.updated_at.tzinfo else lab.updated_at.replace(tzinfo=UTC)
        if updated > cutoff:
            continue
        try:
            destroy_lab(lab, session)
        except Exception as exc:
            _LOGGER.warning("stopped_delete_failed", extra={"lab": lab.id, "error": str(exc)})
            continue
        deleted.append(lab.id or 0)
    return deleted
