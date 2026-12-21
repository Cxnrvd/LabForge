"""What this installation is, and what this computer can run. Read only, nothing leaves the machine."""

from __future__ import annotations

import platform
from importlib import metadata
from typing import Any

from fastapi import APIRouter

from labforge_core.services import hostfit
from labforge_core.settings import get_settings

router = APIRouter(prefix="/system", tags=["system"])


def installed_version() -> str:
    try:
        return metadata.version("labforge-api")
    except metadata.PackageNotFoundError:
        return "0.1.0"


@router.get("/about")
def about() -> dict[str, Any]:
    """The installed version and where its data lives.

    LabForge does not look for newer versions: that needs the internet, which it never contacts on its own,
    so ``update_check`` says so instead of guessing.
    """
    return {
        "version": installed_version(),
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "workspace_root": str(get_settings().workspace_root),
        "update_check": {
            "built": False,
            "reason": "LabForge does not contact the internet, so it cannot know whether a newer version exists.",
        },
    }


@router.get("/fit")
def fit() -> dict[str, Any]:
    """This computer's CPU, memory and free disk, and which bundled templates fit in them."""
    return hostfit.fit(get_settings().workspace_root)
