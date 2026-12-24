"""README and templates must not point at docs/ files git doesn't track (retest item 7).

docs/labs/the-beacon.md and docs/labs/account-compromise-chain.md live only on
the owner's machine (.gitignore blocks *.md under docs/labs), so a clone that
followed those pointers found nothing. Guard against it coming back: every
docs/ path mentioned in the README or a template description must be a file git
actually tracks. References inside an http(s) URL (e.g. a vendor's docs site)
are not repo paths and are ignored.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = REPO_ROOT / "packages" / "schema" / "templates"
_URL = re.compile(r"https?://\S+")
_DOCREF = re.compile(r"docs/[A-Za-z0-9_][A-Za-z0-9_./-]*")


def _is_git_checkout() -> bool:
    try:
        r = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files", "--error-unmatch", "README.md"],
            capture_output=True, timeout=15,
        )
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _tracked(path: str) -> bool:
    r = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "--error-unmatch", path],
        capture_output=True, timeout=15,
    )
    return r.returncode == 0


def _doc_refs(text: str) -> set[str]:
    # Drop URLs first so a path inside a vendor docs link is not mistaken for a
    # repo path, then collect docs/ references and trim trailing punctuation.
    stripped = _URL.sub(" ", text)
    return {m.rstrip(").,;:`'\"") for m in _DOCREF.findall(stripped)}


def _sources() -> list[tuple[str, str]]:
    out = [("README.md", (REPO_ROOT / "README.md").read_text(encoding="utf-8"))]
    for p in sorted(TEMPLATES.glob("*.json")):
        out.append((f"templates/{p.name}", p.read_text(encoding="utf-8")))
    return out


def test_no_doc_reference_points_at_an_untracked_file():
    if not _is_git_checkout():
        pytest.skip("not a git checkout; cannot verify tracked state")
    offenders = []
    for name, text in _sources():
        for ref in sorted(_doc_refs(text)):
            if not _tracked(ref):
                offenders.append(f"{name} -> {ref}")
    assert not offenders, "References to docs/ files git does not track:\n" + "\n".join(offenders)
