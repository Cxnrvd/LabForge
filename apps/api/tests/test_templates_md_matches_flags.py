"""docs/guide/testing.md and the schema templates' experimental flags must agree.

docs/guide/testing.md is the human-readable source for which templates are supported
and which are experimental. The LabConfig.experimental flag in each
packages/schema/templates/*.json is the machine-readable copy the gallery,
the API and the build code act on. If one says supported and the other says
experimental, something has drifted; this test fails loud rather than quiet.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
TESTING_MD = REPO_ROOT / "docs" / "guide" / "testing.md"
LAB_PAGES = REPO_ROOT / "docs" / "guide" / "labs"
TEMPLATES_DIR = REPO_ROOT / "packages" / "schema" / "templates"


def _md_flags() -> dict[str, bool]:
    """Parse docs/guide/testing.md's table: map template id -> is_experimental.

    A row's last column is "Supported" or "Experimental".
    """
    text = TESTING_MD.read_text(encoding="utf-8")
    # Rows look like `| [Name](labs/<id>.md) | ... | <result> |`.
    row = re.compile(r"^\| \[[^\]]+\]\(labs/([a-z0-9-]+)\.md\) \|.*\|\s*([^|]+?)\s*\|\s*$", re.MULTILINE)
    out: dict[str, bool] = {}
    for tid, result in row.findall(text):
        assert result in {"Supported", "Experimental"}, f"{tid}: unknown result {result!r}"
        out[tid] = result == "Experimental"
    return out


def _json_flags() -> dict[str, bool]:
    out: dict[str, bool] = {}
    for p in sorted(TEMPLATES_DIR.glob("*.json")):
        if p.name.startswith("._"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        out[p.stem] = bool(data.get("experimental", False))
    return out


def test_templates_md_and_json_agree_on_experimental_flag():
    md = _md_flags()
    js = _json_flags()
    only_md = set(md) - set(js)
    only_js = set(js) - set(md)
    assert not only_md, f"docs/guide/testing.md has rows for templates with no JSON file: {sorted(only_md)}"
    assert not only_js, f"Templates have no row in docs/guide/testing.md: {sorted(only_js)}"
    mismatches = {t: (md[t], js[t]) for t in md if md[t] != js[t]}
    assert not mismatches, (
        "docs/guide/testing.md verdict and template JSON 'experimental' disagree. "
        "Each entry is {template_id: (md_experimental, json_experimental)}: "
        f"{mismatches}"
    )


def test_every_experimental_template_has_a_reason():
    for p in sorted(TEMPLATES_DIR.glob("*.json")):
        if p.name.startswith("._"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("experimental", False):
            reason = data.get("experimental_reason")
            assert isinstance(reason, str) and reason.strip(), (
                f"{p.stem}: experimental=true with no non-empty experimental_reason"
            )


def test_experimental_reasons_are_written_for_users_not_engineers():
    """The reason text shows in the gallery preview. Keep it in plain English:
    no S-numbers (``S48``), commit hashes (``1cf59c6``, ``f04541f``), Vagrant
    or Windows exit codes (``267014``, ``VERR_NEM_VM_CREATE_FAILED``), plugin
    or error names (``vagrant-vmware-desktop``, ``dhcplease``). The technical
    detail belongs in docs/guide/testing.md, not in the reason text.
    """
    import re

    # Each entry: (regex, label). Case-sensitive except where noted.
    forbidden = [
        (re.compile(r"\bS\d+\b"), "S-number (e.g. S48)"),
        # 7+ hex chars in a row: git short-sha and up.
        (re.compile(r"\b[0-9a-f]{7,40}\b"), "commit hash"),
        (re.compile(r"\bVERR_[A-Z_]+"), "VirtualBox error code (VERR_...)"),
        # Standalone 5-6 digit exit codes (267014 and the like). A year or a
        # byte count in the hundreds is allowed; the 5-6 digit window hits
        # Vagrant / Windows exit codes without false positives on anything
        # in these reasons today.
        (re.compile(r"\bexit(?:\s+code)?\s+\d{5,6}\b", re.IGNORECASE),
         "exit code (exit NNNNN)"),
        (re.compile(r"\b\d{5,6}\b"), "5-6 digit number (likely an exit code)"),
        (re.compile(r"vagrant-vmware-desktop", re.IGNORECASE),
         "plugin name (vagrant-vmware-desktop)"),
        (re.compile(r"\bdhcplease\b", re.IGNORECASE), "plugin-internal term (dhcplease)"),
        (re.compile(r"\bprovisioner-complete\b", re.IGNORECASE),
         "internal state name (provisioner-complete)"),
        (re.compile(r"NAT pinning", re.IGNORECASE),
         "internal workaround name (NAT pinning)"),
    ]

    problems: list[str] = []
    for p in sorted(TEMPLATES_DIR.glob("*.json")):
        if p.name.startswith("._"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        reason = data.get("experimental_reason") or ""
        if not reason:
            continue
        for rx, label in forbidden:
            hit = rx.search(reason)
            if hit:
                problems.append(f"{p.stem}: reason contains {label}: {hit.group(0)!r}")
    assert not problems, (
        "experimental_reason text must be written for users; the technical "
        "detail belongs in docs/guide/testing.md. Problems:\n  " + "\n  ".join(problems)
    )


# --- README lab table and lab pages ---

README = REPO_ROOT / "README.md"
_LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)|(?:src|href)=\"([^\"#]+)\"")


def _readme_labs() -> dict[str, int]:
    """Template id -> number of machines, from the tables under "## The labs"."""
    text = README.read_text(encoding="utf-8")
    m = re.search(r"^## The labs$(.*?)^## ", text, flags=re.DOTALL | re.MULTILINE)
    assert m, 'README.md has no "## The labs" section'
    row = re.compile(r"^\| \[[^\]]+\]\(docs/guide/labs/([a-z0-9-]+)\.md\) \|[^|]*\| (\d+) \|", re.MULTILINE)
    return {tid: int(n) for tid, n in row.findall(m.group(1))}


def test_readme_lists_every_lab_with_its_machine_count():
    want = {}
    for p in TEMPLATES_DIR.glob("*.json"):
        if not p.name.startswith("._"):
            want[p.stem] = len(json.loads(p.read_text(encoding="utf-8"))["nodes"])
    assert _readme_labs() == want


def test_every_lab_has_a_page():
    pages = {p.stem for p in LAB_PAGES.glob("*.md")} - {"README"}
    assert pages == set(_json_flags())


def test_links_and_pictures_in_the_readme_and_guide_exist():
    missing = []
    for page in [README, *(REPO_ROOT / "docs" / "guide").rglob("*.md")]:
        for groups in _LINK.findall(page.read_text(encoding="utf-8")):
            target = groups[0] or groups[1]
            if target and "://" not in target and not (page.parent / target).exists():
                missing.append(f"{page.relative_to(REPO_ROOT)} -> {target}")
    assert not missing, "Broken links:\n" + "\n".join(missing)
