"""Take deleted LabForge machines out of VMware Workstation's own list.

Deleting a lab deletes its machines, but VMware keeps each one in its library and as an open tab. One
window takes only so many: after enough labs ``vmrun start`` waits five minutes and then says "There was
an error in communication". VMware has no command that closes a tab, and it writes its list when it
closes, so this works on the two files while VMware is closed.

Only entries that LabForge's own builds made, and whose file is gone, are removed. A copy of each file is
kept next to it.
"""

from __future__ import annotations

import codecs
import logging
import os
import re
import threading
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Any

from labforge_core.services import hostenv
from labforge_core.settings import get_settings

#: Where Vagrant puts the machines of a lab: ...\<lab>\.vagrant\machines\<name>\vmware_desktop\<id>\<box>.vmx
_LAB_VMX = re.compile(r"\\\.vagrant\\machines\\[^\\]+\\vmware_desktop\\[^\\]+\\[^\\]+\.vmx$", re.IGNORECASE)
_LINE = re.compile(r'^(?P<group>vmlist|index|pref\.ws\.session\.window\d+\.tab)(?P<n>\d+)\.(?P<key>\S+)\s*=\s*"(?P<value>.*)"\s*$')
_LOGGER = logging.getLogger(__name__)
_LOCK = threading.Lock()
BACKUP = ".labforge-backup-"
_KEEP_BACKUPS = 3


class VmwareListError(RuntimeError):
    """The list cannot be changed now. The text says why and what to do."""


def _folder() -> Path | None:
    roaming = os.environ.get("APPDATA")
    return Path(roaming) / "VMware" if hostenv.is_windows() and roaming else None


def _is_open() -> bool:
    """Is a VMware window open? When Windows does not answer, say yes: then nothing is written."""
    proc = hostenv._run(["tasklist", "/FI", "IMAGENAME eq vmware.exe", "/FO", "CSV", "/NH"])
    return proc is None or proc.returncode != 0 or "vmware.exe" in proc.stdout.lower()


def _read(path: Path) -> tuple[list[str], str]:
    raw = path.read_bytes()
    said = re.match(rb'\s*\.encoding\s*=\s*"([^"]+)"', raw)
    encoding = said.group(1).decode("ascii", "replace") if said else "utf-8"
    try:
        codecs.lookup(encoding)
        return raw.decode(encoding).splitlines(), encoding
    except (LookupError, UnicodeDecodeError) as exc:
        raise VmwareListError(f"{path.name} could not be read, so nothing was changed.") from exc


def _gone(vmx: str) -> bool:
    """The file is deleted. On a drive that is not connected nothing is known, so that is a no."""
    if not _LAB_VMX.search(vmx):
        return False
    drive = PureWindowsPath(vmx).anchor
    return bool(drive) and _exists(drive) and not _exists(vmx)


def _exists(path: str) -> bool:
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True  # It may be there: leave it alone.
    return True


def _values(lines: list[str], group: str, key: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in lines:
        m = _LINE.match(line)
        if m and m["group"] == group and m["key"].lower() == key.lower():
            found[m["n"]] = m["value"]
    return found


def _dead(lines: list[str]) -> dict[str, str]:
    """Number in the list -> path, of LabForge machines whose file is gone."""
    names = _values(lines, "vmlist", "DisplayName")
    return {
        n: vmx
        for n, vmx in _values(lines, "vmlist", "config").items()
        if names.get(n, "").lower().startswith("labforge-") and _gone(vmx)
    }


def _without(lines: list[str], group: str, drop: set[str]) -> list[str]:
    """``lines`` without the numbered entries in ``drop``, the others numbered on without a gap."""
    new_number: dict[str, str] = {}
    out: list[str] = []
    numbers = sorted({int(m["n"]) for line in lines if (m := _LINE.match(line)) and m["group"] == group})
    start = numbers[0] if numbers else 0
    for n in numbers:
        if str(n) not in drop:
            new_number[str(n)] = str(start + len(new_number))
    for line in lines:
        m = _LINE.match(line)
        if m and m["group"] == group:
            if m["n"] in drop:
                continue
            line = f"{group}{new_number[m['n']]}{line[m.end('n'):]}"
        elif drop and re.match(rf'^{re.escape(group)}\.count\s*=', line):
            line = f'{group}.count = "{len(new_number)}"'
        out.append(line)
    return out


def _clean_inventory(lines: list[str]) -> list[str]:
    dead = _dead(lines)
    paths = {vmx.lower() for vmx in dead.values()}
    out = _without(lines, "vmlist", set(dead))
    return _without(out, "index", {n for n, vmx in _values(out, "index", "id").items() if vmx.lower() in paths})


def _clean_tabs(lines: list[str], dead: set[str]) -> list[str]:
    """Close the tabs of ``dead`` machines, and of any other deleted machine in the folder for labs."""
    labs = str(get_settings().workspace_root).lower().rstrip("\\") + "\\"
    out = lines
    for group in sorted({m["group"] for line in lines if (m := _LINE.match(line)) and m["group"].endswith(".tab")}):
        drop = {n for n, vmx in _values(out, group, "file").items() if vmx.lower() in dead or (vmx.lower().startswith(labs) and _gone(vmx))}
        had_focus = any(_values(out, group, "focused").get(n) == "TRUE" for n in drop)
        out = _without(out, group, drop)
        if had_focus:
            first = next(iter(_values(out, group, "focused")), None)
            out = [f'{group}{first}.focused = "TRUE"' if line.startswith(f"{group}{first}.focused") else line for line in out]
    return out


def report() -> dict[str, Any]:
    """How many deleted LabForge machines VMware still lists, and whether VMware is open now."""
    folder = _folder()
    path = folder / "inventory.vmls" if folder else None
    if path is None or not path.is_file():
        return {"supported": False, "open": False, "total": 0, "dead": 0}
    lines, _ = _read(path)
    return {
        "supported": True,
        "open": _is_open(),
        # VMware also writes empty places (config = "") and its own folders here.
        "total": sum(v.lower().endswith(".vmx") for v in _values(lines, "vmlist", "config").values()),
        "dead": len(_dead(lines)),
    }


def clean_at_start() -> None:
    """Clean up when LabForge starts, if VMware is closed. A problem here never stops LabForge."""
    try:
        state = report()
        if state["dead"] and not state["open"]:
            _LOGGER.info("vmware_list_cleaned", extra={"removed": clean()["removed"]})
    except Exception as exc:
        _LOGGER.warning("vmware_list_clean_failed", extra={"error": str(exc)})


def clean() -> dict[str, Any]:
    """Remove the deleted LabForge machines from VMware's list and its tabs."""
    with _LOCK:
        return _clean()


def _clean() -> dict[str, Any]:
    folder = _folder()
    inventory = folder / "inventory.vmls" if folder else None
    if folder is None or inventory is None or not inventory.is_file():
        raise VmwareListError("VMware Workstation has no list of machines on this computer.")
    todo: list[tuple[Path, list[str], str]] = []
    lines, encoding = _read(inventory)
    dead = {vmx.lower() for vmx in _dead(lines).values()}
    new = _clean_inventory(lines)
    if new != lines:
        todo.append((inventory, new, encoding))
    preferences = folder / "preferences.ini"
    if preferences.is_file():
        lines, encoding = _read(preferences)
        new = _clean_tabs(lines, dead)
        if new != lines:
            todo.append((preferences, new, encoding))
    if _is_open():
        raise VmwareListError("VMware is open, and it would write its old list back. Shut down your machines, close VMware and try again.")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        for path, text, enc in todo:
            path.with_name(f"{path.name}{BACKUP}{stamp}").write_bytes(path.read_bytes())
            part = path.with_name(f"{path.name}.labforge-new")
            part.write_bytes(("\r\n".join(text) + "\r\n").encode(enc))
            os.replace(part, path)
            for extra in sorted(path.parent.glob(f"{path.name}{BACKUP}*"))[:-_KEEP_BACKUPS]:
                extra.unlink(missing_ok=True)
    except OSError as exc:
        raise VmwareListError(f"VMware's list could not be written: {exc.strerror or exc}.") from exc
    return {"removed": len(dead), "folder": str(folder)}
